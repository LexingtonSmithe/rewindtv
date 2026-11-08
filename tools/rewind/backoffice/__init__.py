"""The back office (back-office spec): a small website on the owner's own machine for managing the catalogue, started
when needed by `python -I tools/catalogue.py backoffice`. Its first page adds a title by link.

A front door, like the command line: it may import the services, the library and the store; nothing imports it but
`cli.py`. `server.py` serves the page and the JSON API on 127.0.0.1; `api.py` has one function per endpoint;
`forms.py` turns the page's JSON into a request.
"""
