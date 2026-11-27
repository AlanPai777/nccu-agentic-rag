"""
rag/capabilities/recent/
Answers questions about what is new on the university's sites, by reading list pages (announcements, events) when the question is
asked, not from the snapshot.

The core is split so that it does not depend on who calls it:

    timeintent.py   the time window a question means
    parse.py        a list page's html -> items (title, link, date, unit)
    organize.py     items + window -> what to show, with the fill rule
    registry.py     which list pages exist, read from data/recent-pages.csv

These four touch neither the network nor the graph. Two more modules read the pages and word the result, still without the graph,
so that a scheduled job could use them:

    collect.py      reads the list pages of the registry (cache, robots.txt, fetch, browser, parse)
    message.py      what was read -> the message that carries it into the conversation

    node.py         the graph node, the only module that knows about the conversation
"""
