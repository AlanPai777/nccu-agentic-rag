"""
rag/capabilities/recent/
Answers questions about what is new on the university's sites, by reading list pages (announcements, events) when the question is
asked, not from the snapshot.

The core is split so that it does not depend on who calls it:

    timeintent.py   the time window a question means
    parse.py        a list page's html -> items (title, link, date, unit)
    organize.py     items + window -> what to show, with the fill rule
    registry.py     which list pages exist, read from data/recent-pages.csv

Nothing in these modules touches the network or the graph. A node, or a scheduled job, fetches the pages and calls them.
"""
