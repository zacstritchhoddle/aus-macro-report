"""What a move in each indicator generally means for people, in plain words.

The data choose which sentence is shown: each indicator has one for a rise, one for a fall and one for no change.
The sentences describe what such a move tends to mean and make no claim about the latest figures.
"""

MEANINGS: dict[str, dict[str, str]] = {
    "cpi_m_10001": {
        "up": "When prices rise faster, the same pay packet buys a little less each week, and people on fixed incomes or low wages usually feel the squeeze first.",
        "down": "Slower inflation usually means prices climb less quickly than before, giving household budgets and pay rises a better chance to keep up with the cost of living.",
        "flat": "When inflation holds steady, prices keep changing at about the same pace as before, so the pressure on household budgets is neither easing nor building.",
    },
    "cpi_m_999902": {
        "up": "With the most extreme price swings set aside, a rise suggests price pressure is spreading widely, which usually makes the Reserve Bank slower to cut interest rates.",
        "down": "Easing underlying inflation suggests the broad pace of price rises is cooling, which tends to give the Reserve Bank more room to lower interest rates over time.",
        "flat": "Steady underlying inflation means the general pace of price rises has not shifted much, so it gives the Reserve Bank little new reason to change course.",
    },
    "cpi_m_104101": {
        "up": "When goods like food, fuel and clothing get dearer more quickly, the extra cost shows up at the checkout and weighs most on households with little to spare.",
        "down": "Slower price rises for goods like groceries, petrol and furniture tend to make the regular shop and bigger household purchases a little easier to manage.",
        "flat": "When goods inflation holds steady, the prices of things like groceries and petrol are moving at about the same pace as before, leaving the checkout pressure unchanged.",
    },
    "cpi_m_104104": {
        "up": "Services such as rent, insurance, childcare and haircuts depend heavily on local wages and costs, so faster price rises here tend to be stubborn and slow to reverse.",
        "down": "Slower price rises for services like rent, insurance and childcare tend to bring real relief, since these are regular bills that households find hard to cut back on.",
        "flat": "Steady services inflation means regular bills like rent, insurance and childcare are moving at much the same pace as before, so there is no fresh relief or strain.",
    },
    "unemployment_rate": {
        "up": "A higher unemployment rate means a larger share of people who want work cannot find it, and workers usually have less bargaining power to ask for pay rises.",
        "down": "A lower unemployment rate means more of the people looking for work are finding it, and employers usually have to compete harder for staff, often with better pay.",
        "flat": "An unchanged unemployment rate means the share of job seekers unable to find work is holding steady, so the job market is neither tightening nor loosening much.",
    },
    "participation_rate": {
        "up": "A higher participation rate means a larger share of adults are working or actively looking for work, often a sign that jobs feel easier to get.",
        "down": "A lower participation rate means a smaller share of adults are working or looking for work, which can reflect retirement, study, caring duties or people giving up the search.",
        "flat": "A steady participation rate means the share of adults working or looking for work has barely changed, so the workforce is moving in step with the adult population.",
    },
    "employment_to_population": {
        "up": "A higher employment-to-population ratio means a bigger share of adults actually have jobs, which tends to signal that work is getting easier to find.",
        "down": "A lower employment-to-population ratio means a smaller share of adults have jobs, whether because work is harder to find or because more people are retired, studying or caring.",
        "flat": "When the share of adults with a job holds steady, employment is moving roughly in line with the population, leaving the overall reach of work unchanged.",
    },
    "employed": {
        "up": "More people in work means more households with a pay packet, though jobs also need to grow faster than the population before work becomes genuinely easier to find.",
        "down": "Fewer people in work means some households have lost a pay packet, and a falling number of jobs is often among the clearer signs that an economy is slowing.",
        "flat": "When the number of people in work barely changes, any growth in the population means work can quietly become harder to find for newcomers and school leavers.",
    },
    "wpi": {
        "up": "Faster wage growth means pay for the same job is rising more quickly, whether or not that keeps up with what things cost.",
        "down": "Slower wage growth means pay for the same job is rising less quickly, which makes it harder for workers to keep pace with the cost of living.",
        "flat": "Steady wage growth means pay for the same job is moving at about the same pace as before, so whether workers are better off depends on prices.",
    },
    "real_wpi": {
        "up": "When real wage growth improves, pay is doing better against prices than before, so workers are either gaining more ground or losing less of it than they were.",
        "down": "A weaker reading means pay is faring worse against prices than before, so the typical worker's spending power is either growing more slowly or shrinking faster.",
        "flat": "Real wage growth holding steady means pay and prices are moving at much the same relative pace as before, so workers' spending power is changing no faster or slower.",
    },
    "gdp_q": {
        "up": "A quicker pace of quarterly growth means the economy's output did better than in the previous quarter, which, if it lasts, tends to support jobs and incomes.",
        "down": "Slower quarterly growth means the economy's output lost some momentum, and while one weak quarter proves little, several in a row usually mean fewer new jobs.",
        "flat": "Growth running at about the same pace as the previous quarter means the economy's momentum has not shifted much either way in the short run.",
    },
    "gdp_y": {
        "up": "Stronger annual growth tends to mean more hiring and fuller order books, though some of any growth simply comes from having more people to produce and spend.",
        "down": "Slower annual growth suggests the economy has lost momentum over the year, which tends to mean softer hiring and tighter budgets for businesses and governments alike.",
        "flat": "Annual growth holding steady means the economy is expanding, or shrinking, at about the same pace as before, with no clear shift in momentum over the year.",
    },
    "gdppc_y": {
        "up": "Faster growth in output per person is a better guide to whether living standards are improving, because it strips out the effect of simply having more people.",
        "down": "Slower growth per person means the economy is doing less to lift average living standards, even if total output is still growing because the population is.",
        "flat": "Steady growth per person means average living standards are changing at about the same pace as before, once the number of people sharing the economy's output is allowed for.",
    },
    "saving_ratio": {
        "up": "A higher saving ratio means households are putting aside a bigger share of their income, which builds a buffer but can leave shops and services with fewer sales.",
        "down": "A lower saving ratio means households are keeping a smaller share of income in reserve, either by choice or because everyday costs leave less to spare.",
        "flat": "A steady saving ratio means households are keeping roughly the same share of their income aside as before, so spending is moving broadly in step with income.",
    },
    "business_investment_q": {
        "up": "Faster growth in business investment suggests firms are more willing to spend on machines, buildings and software, which tends to lift how much workers can produce and earn later on.",
        "down": "Slower growth in business investment suggests firms are more cautious about spending on new equipment and buildings, which can mean fewer jobs and weaker pay growth down the track.",
        "flat": "Business investment changing at about the same pace as before suggests firms' appetite for new equipment, buildings and software has not shifted much.",
    },
    "new_loans_q": {
        "up": "When new home lending grows faster or falls less than before, borrowing for housing is strengthening, which tends to push house prices up over time.",
        "down": "When new home lending grows more slowly or falls further, fewer or smaller mortgages are being taken out, which can take some heat out of the housing market.",
        "flat": "New home lending changing at a similar pace to before suggests appetite for housing loans, and the pressure it puts on house prices, has not shifted much.",
    },
    "tot": {
        "up": "A rise in the terms of trade means export prices rose relative to import prices, which tends to lift national income and tax revenue.",
        "down": "A fall in the terms of trade means export prices fell relative to import prices, which tends to slow the growth of national income.",
        "flat": "Export and import prices moving together leaves trade prices giving national income no fresh lift or knock.",
    },
    "goods_balance": {
        "up": "A move towards surplus means the value of goods Australia sells abroad is rising relative to what it buys, which tends to add to national income from trade.",
        "down": "A move towards deficit means imported goods are gaining on exports in value, which is not always bad news, since strong spending at home often pulls in imports.",
        "flat": "When the goods balance barely moves, exports and imports are changing roughly in step, so trade is making about the same contribution to income as before.",
    },
    "current_account": {
        "up": "A move towards surplus means Australia is leaning less on foreign money to fund its spending and investment, or lending more of its own savings abroad.",
        "down": "A shift towards deficit means the country is drawing more on foreign money to fund spending and investment, so more of its future income tends to flow overseas.",
        "flat": "A current account balance that holds steady means the country's reliance on, or lending to, the rest of the world has not shifted much.",
    },
    "aud_usd": {
        "up": "A stronger Australian dollar makes overseas holidays and imported goods cheaper for Australians, but makes exports and local tourism dearer for foreign buyers.",
        "down": "A weaker Australian dollar makes imports and overseas travel dearer, but helps exporters, farmers and local tourism by making what Australia sells cheaper for foreign buyers.",
        "flat": "A steady Australian dollar leaves the cost of imports, overseas travel and exports for foreign buyers much as it was, at least against the US dollar.",
    },
    "cash_rate": {
        "up": "A higher cash rate usually lifts mortgage and loan repayments and the interest savers earn, with the aim of cooling spending and bringing inflation down.",
        "down": "Cutting the cash rate tends to lower repayments on variable mortgages and other loans, but also the interest paid on savings, to encourage spending and hiring.",
        "flat": "An unchanged cash rate keeps the Reserve Bank's influence on loan repayments and savings returns broadly where it was, though lenders can still adjust their own rates.",
    },
    "mortgage_rate_outstanding": {
        "up": "A higher average rate on existing mortgages means many homeowners are paying more interest each month, leaving less for everything else in the household budget.",
        "down": "A lower average rate on existing mortgages means many homeowners are paying less interest, freeing up some money for other spending or paying the loan down faster.",
        "flat": "When the average rate on existing mortgages holds steady, the interest homeowners pay on each dollar they owe is broadly unchanged, though individual loans can still move.",
    },
    "credit_housing": {
        "up": "Faster growth in housing credit means households are adding to their mortgage debt more quickly, which can support house prices but leaves borrowers more exposed to higher rates.",
        "down": "Slower growth in housing credit means households are adding to mortgage debt less quickly, which tends to ease pressure on house prices and on how stretched borrowers are.",
        "flat": "Steady growth in housing credit means the stock of mortgage debt is changing at about the same rate as before, giving house prices no fresh push from borrowing.",
    },
    "credit_business": {
        "up": "Faster growth in business credit means firms are borrowing more quickly, often to expand or invest, though businesses also borrow more when cash flow is tight.",
        "down": "Slower growth in business credit means firms are taking on new debt less quickly, which can point to caution about the future or tighter lending conditions.",
        "flat": "Steady growth in business credit suggests firms' appetite for borrowing, and banks' willingness to lend to them, has not shifted much.",
    },
    "real_cash_rate": {
        "up": "A higher real cash rate means interest rates have risen relative to underlying inflation, so borrowing costs more once price rises are allowed for and spending tends to slow.",
        "down": "A lower real cash rate means interest rates have fallen relative to underlying inflation, so once price rises are allowed for, borrowing costs less and the brake on spending is lighter.",
        "flat": "A steady real cash rate means interest rates and underlying inflation are moving together, so the Reserve Bank's grip on spending has barely changed.",
    },
    "icp": {
        "up": "Higher prices for the commodities Australia exports, such as iron ore, coal, gas and gold, tend to lift mining profits, tax revenue and national income, and often support the Australian dollar.",
        "down": "Lower prices for the commodities Australia exports tend to squeeze mining profits and tax revenue and slow the growth of national income, and can weigh on the Australian dollar.",
        "flat": "When commodity prices barely move, the income Australia earns from its resource and farm exports, and the tax collected on it, gets no fresh lift or knock from prices.",
    },
    "commodity_exports": {
        "up": "Higher earnings from commodity exports mean more money flowing into the country from mining and farming, which supports company profits, government revenue and the trade balance.",
        "down": "Lower earnings from commodity exports mean less money flowing in from mining and farming, which tends to weigh on company profits, government revenue and the trade balance.",
        "flat": "Commodity export earnings holding steady leave the money flowing in from mining and farming, and its support for profits and revenue, much as it was a year earlier.",
    },
}
