"""Tests for the HTTP reader, the RBA CSV reader and the ABS glossary reader. The inputs are small synthetic
responses and pages in the publishers' formats; the expected values are written out by hand."""
import http.client
import io
import socket
import threading
import time
import unittest
import urllib.error
from unittest import mock

from ausmacro.sources import glossary, http as ahttp, rba_csv


class Response(io.BytesIO):
    length = 0  # as http.client's response has once its whole body has been read

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def http_error(code):
    return urllib.error.HTTPError("https://example.org/x", code, "error", {}, None)


class ModuleGetTests(unittest.TestCase):
    """http.get, the reader outside a run, through a stand-in for urllib's urlopen."""

    def read(self, outcomes):
        calls = []

        def urlopen(req, timeout):
            calls.append(timeout)
            outcome = outcomes[len(calls) - 1]
            if isinstance(outcome, BaseException):
                raise outcome
            return Response(outcome)

        with mock.patch("urllib.request.urlopen", urlopen), mock.patch("time.sleep"):
            try:
                return ahttp.get("https://example.org/x"), calls
            except Exception as exc:
                return exc, calls

    def test_a_4xx_answer_is_not_retried(self):
        result, calls = self.read([http_error(404), b"never", b"never"])
        self.assertIsInstance(result, urllib.error.HTTPError)
        self.assertEqual(len(calls), 1)

    def test_a_5xx_answer_is_retried(self):
        result, calls = self.read([http_error(503), b"body"])
        self.assertEqual((result, len(calls)), (b"body", 2))

    def test_a_response_that_ends_before_its_stated_length_is_not_accepted(self):
        """A publisher's server that closes the connection part way, over a real socket."""
        with socket.create_server(("127.0.0.1", 0)) as server:
            def answer():
                conn, _ = server.accept()
                with conn:
                    conn.recv(4096)
                    conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\n24-Dec-2026,0.6")
            thread = threading.Thread(target=answer)
            thread.start()
            with self.assertRaises(http.client.IncompleteRead):
                ahttp._open(f"http://127.0.0.1:{server.getsockname()[1]}/", "*/*", 5, 5, time.monotonic)
            thread.join()

    def test_a_truncated_response_is_retried(self):
        result, calls = self.read([http.client.IncompleteRead(b"part"), b"whole body"])
        self.assertEqual((result, len(calls)), (b"whole body", 2))

    def test_each_network_read_waits_at_most_20_seconds(self):
        result, calls = self.read([b"body"])
        self.assertEqual((result, calls), (b"body", [20]))


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class SessionTests(unittest.TestCase):
    def session(self, outcomes, deadline=None):
        clock, calls = Clock(), []

        def opener(url, accept, timeout, budget, clk):
            calls.append(url)
            clock.now += 1
            outcome = outcomes.get(url, [b"ok"]).pop(0) if outcomes.get(url) else b"ok"
            if isinstance(outcome, BaseException):
                raise outcome
            return outcome

        return ahttp.Session(deadline_seconds=deadline, clock=clock, sleep=clock.sleep, opener=opener), calls, clock

    def test_a_host_that_times_out_twice_is_not_read_again_in_the_run(self):
        dead = "https://www.rba.gov.au/a.csv"
        s, calls, _ = self.session({dead: [socket.timeout("timed out")] * 3})
        with self.assertRaises(socket.timeout):
            s.get(dead)
        self.assertEqual(calls, [dead, dead])  # gave up after the second timeout, not the third try
        with self.assertRaisesRegex(ahttp.Skipped, "www.rba.gov.au timed out 2 times in a row in this run"):
            s.get("https://www.rba.gov.au/b.html")
        self.assertEqual(len(calls), 2)
        self.assertEqual(s.get("https://www.abs.gov.au/c.html"), b"ok")  # other hosts are still read

    def test_isolated_timeouts_on_a_host_do_not_stop_it_being_read(self):
        """The count is of timeouts in a row: a successful read from the host starts it again, so one slow read early
        in the run and one later do not stop the later source's retry or every source after it."""
        a, b, c, d = (f"https://www.abs.gov.au/{p}.html" for p in "abcd")
        s, calls, _ = self.session({a: [socket.timeout("timed out"), b"a"], c: [socket.timeout("timed out"), b"c"]})
        self.assertEqual([s.get(u) for u in (a, b, c, d)], [b"a", b"ok", b"c", b"ok"])
        self.assertEqual(calls, [a, a, b, c, c, d])

    def test_timeouts_in_a_row_across_addresses_on_one_host_still_stop_it(self):
        a, b = "https://www.rba.gov.au/a.csv", "https://www.rba.gov.au/b.csv"
        s, calls, _ = self.session({a: [socket.timeout("timed out"), b"a"], b: [socket.timeout("timed out")] * 3})
        self.assertEqual(s.get(a), b"a")
        with self.assertRaises(socket.timeout):
            s.get(b)  # first timeout in a row, retried, second in a row: given up
        self.assertEqual(calls, [a, a, b, b])
        with self.assertRaisesRegex(ahttp.Skipped, "timed out 2 times in a row"):
            s.get("https://www.rba.gov.au/c.csv")

    def test_a_slow_response_is_not_tried_again_and_counts_once_towards_the_host_breaker(self):
        """A response still arriving after MAX_SECONDS would take as long again: it is given up at once, and a second
        one in a row from the host stops it, so a slow host costs at most two such reads and the rest are read."""
        big, other = "https://budget.gov.au/big.pdf", "https://budget.gov.au/other.pdf"
        s, calls, _ = self.session({big: [ahttp.ReadTimeout("response took longer than 120 s"), b"pdf"],
                                    other: [ahttp.ReadTimeout("response took longer than 120 s"), b"pdf"]})
        with self.assertRaises(ahttp.ReadTimeout):
            s.get(big)
        self.assertEqual(calls, [big])
        with self.assertRaises(ahttp.ReadTimeout):
            s.get(other)
        with self.assertRaisesRegex(ahttp.Skipped, "budget.gov.au timed out 2 times in a row"):
            s.get("https://budget.gov.au/third.pdf")
        self.assertEqual(calls, [big, other])
        self.assertEqual(s.get("https://www.abs.gov.au/next.html"), b"ok")

    def test_a_slow_response_between_quick_ones_does_not_stop_the_host(self):
        a, b, c = "https://budget.gov.au/a.htm", "https://budget.gov.au/b.pdf", "https://budget.gov.au/c.htm"
        s, calls, _ = self.session({b: [ahttp.ReadTimeout("response took longer than 120 s")]})
        self.assertEqual(s.get(a), b"ok")
        with self.assertRaises(ahttp.ReadTimeout):
            s.get(b)
        self.assertEqual(s.get(c), b"ok")
        self.assertEqual(calls, [a, b, c])

    def test_a_timeout_wrapped_by_urllib_counts_as_a_timeout(self):
        url = "https://budget.gov.au/x.pdf"
        s, calls, _ = self.session({url: [urllib.error.URLError(socket.timeout("timed out"))] * 3})
        with self.assertRaises(urllib.error.URLError):
            s.get(url)
        self.assertEqual(len(calls), 2)

    def test_nothing_is_read_after_the_run_deadline(self):
        s, calls, clock = self.session({}, deadline=60)
        self.assertEqual(s.get("https://www.abs.gov.au/a"), b"ok")
        clock.now = 61
        with self.assertRaisesRegex(ahttp.Skipped, "time limit"):
            s.get("https://www.abs.gov.au/b")
        self.assertEqual(calls, ["https://www.abs.gov.au/a"])

    def test_no_retry_wait_runs_past_the_deadline(self):
        url = "https://www.abs.gov.au/a"
        s, calls, clock = self.session({url: [ConnectionResetError("reset"), b"ok"]}, deadline=2.5)
        with self.assertRaises(ConnectionResetError):
            s.get(url)  # 1.5 s left after the first try, less than the 2 s wait before a retry
        self.assertEqual(len(calls), 1)


RBA_CSV = """\ufeffF1 INTEREST RATES AND YIELDS - MONEY MARKET
Title,Cash Rate Target,Interbank Overnight Cash Rate
Description,Cash Rate Target,Interbank Overnight Cash Rate
Frequency,Daily,Daily
Type,Original,Original
Units,Per cent,Per cent
Source,RBA,RBA
Publication date,03-Dec-2026,03-Dec-2026
Series ID,FIRMMCRTD,FIRMMCRID
02/01/2026,3.60,3.59
13/01/2026,3.60,3.58
{extra}"""


class RbaCsvTests(unittest.TestCase):
    def test_a_date_given_twice_with_different_values_makes_the_table_unreadable(self):
        data = RBA_CSV.format(extra="13/01/2026,3.85,3.58\n").encode()
        with self.assertRaisesRegex(ValueError, "FIRMMCRTD has two values for 2026-01-13: 3.6 and 3.85"):
            rba_csv.parse(data)

    def test_a_date_given_twice_with_the_same_values_is_read_once(self):
        table = rba_csv.parse(RBA_CSV.format(extra="13/01/2026,3.60,3.58\n").encode())
        self.assertEqual(table["FIRMMCRTD"]["observations"], {"2026-01-02": 3.6, "2026-01-13": 3.6})
        self.assertEqual(table["FIRMMCRID"]["observations"], {"2026-01-02": 3.59, "2026-01-13": 3.58})


# A methodology page in the ABS's markup (section headings as in tests/fixtures/pages/abs_lf_methodology.html):
# the Glossary section, then the dated notes on the series' history, then the page's print and edition box.
H2 = '<h2 class="abs-section-title field field--name-field-abs-title field--type-string field--label-hidden">'
METHODOLOGY = f"""<html><body>
<nav><ul><li><a href="#glossary">Glossary</a></li><li><a href="#history">History of changes</a></li></ul></nav>
<main>
{H2}Overview</h2><p>The Labour Force Survey is a monthly survey.</p>
<h4>Overview term</h4><p>Not a glossary entry.</p>
{H2}Glossary</h2>
<h4>Employed</h4><p>Persons aged 15 years and over who worked for one hour or more in the reference week.</p>
<h4>Unemployment rate</h4><p>The number of unemployed persons expressed as a percentage of the labour force.</p>
{H2}History of changes</h2>
<h4>April 1986</h4><p>The definition of employed persons was changed.</p>
<h4>Employed</h4><p>A history note that must not replace the glossary's definition.</p>
</main>
<aside><h4>Citation</h4><ul><li><a href="#">Print current page</a></li><li><a href="#">Print all pages</a></li></ul>
</aside>
<footer><h4>Footer</h4><p>Copyright.</p></footer>
</body></html>"""


class AbsGlossaryTests(unittest.TestCase):
    def test_only_the_glossary_section_is_read(self):
        entries = glossary.abs_headings(METHODOLOGY)
        self.assertEqual(entries, {
            "employed": {"term": "Employed", "definition":
                         "Persons aged 15 years and over who worked for one hour or more in the reference week."},
            "unemployment rate": {"term": "Unemployment rate", "definition":
                                  "The number of unemployed persons expressed as a percentage of the labour force."},
        })

    def test_a_named_section_ends_at_the_next_section(self):
        self.assertEqual(glossary.abs_headings(METHODOLOGY, "History of changes"), {
            "april 1986": {"term": "April 1986", "definition": "The definition of employed persons was changed."},
            "employed": {"term": "Employed", "definition":
                         "A history note that must not replace the glossary's definition."},
        })
        self.assertEqual(glossary.abs_headings(METHODOLOGY, "Analytical series"), {})

    def test_a_page_titled_glossary_is_read_to_the_end_of_its_main_text(self):
        page = ('<h1 class="abs-layout-title">Glossary</h1><h3>Index</h3><p>A number that shows change.</p>'
                '<h3>Weight</h3><p>The importance of an item.</p>'
                '<aside><h3>Citation</h3><ul><li>Print current page</li><li>View all releases</li></ul></aside>')
        self.assertEqual(sorted(glossary.abs_headings(page)), ["index", "weight"])

    def test_a_page_that_never_names_the_glossary_is_read_whole_up_to_its_footer(self):
        page = ("<h4>Index</h4><p>A number that shows change.</p>"
                "<footer><h4>Contact</h4><p>Call us.</p></footer>")
        self.assertEqual(sorted(glossary.abs_headings(page)), ["index"])


    def test_a_section_named_outside_a_heading_ends_at_the_next_h2(self):
        page = ('<div class="accordion"><button>Glossary</button><h3>Index</h3><p>A number that shows change.</p>'
                '<h2>Data downloads</h2><h3>Weight</h3><p>The importance of an item.</p></div>')
        self.assertEqual(sorted(glossary.abs_headings(page)), ["index"])


class GlossaryLengthTests(unittest.TestCase):
    SENTENCE = "A" + "a" * 98 + "."  # one sentence of exactly 100 characters

    def test_an_ordinary_definition_is_kept_whole(self):
        definition = " ".join([self.SENTENCE] * 4)  # 403 characters, far more than any short cut-off
        page = (f'<ul><li><a href="#" class="glossary-term">Inflation</a> &ndash; {definition}</li>'
                '<li><a href="#" class="glossary-term">Cash rate</a> - The interest rate on overnight loans.</li></ul>')
        entries = glossary.rba(page)
        self.assertEqual(entries["inflation"], {"term": "Inflation", "definition": definition})
        self.assertEqual(entries["cash rate"]["definition"], "The interest rate on overnight loans.")
        heads = glossary.abs_headings(f"<h2>Glossary</h2><h4>Index</h4><p>{definition}</p>")
        self.assertEqual(heads["index"]["definition"], definition)

    def test_a_very_long_entry_keeps_whole_sentences_up_to_3000_characters(self):
        # 35 sentences of 100 characters: 29 fit in 3,000 characters with the spaces between them (2,928), 30 do not
        self.assertEqual(len(self.SENTENCE), 100)
        text = " ".join([self.SENTENCE] * 35)
        self.assertEqual(glossary._trim(text), " ".join([self.SENTENCE] * 29))


if __name__ == "__main__":
    unittest.main()
