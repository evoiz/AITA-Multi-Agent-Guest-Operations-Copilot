"""One module per vendor. Each imports its SDK and nothing from the rest of
the application beyond `base` and `protocols`.

Nothing is re-exported here: the factory imports these modules by path, on
demand, so that an uninstalled SDK stays a problem for the provider that needs
it rather than for the package as a whole.
"""
