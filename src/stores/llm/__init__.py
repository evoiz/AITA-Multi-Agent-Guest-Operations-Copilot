"""The generation boundary: contracts, shared behaviour, tools, the factory.

Deliberately free of re-exports. Importing by full path
(`src.stores.llm.factory`, `src.stores.llm.protocols`) keeps a vendor SDK out
of the import graph of everything that merely needs the request and response
shapes, and prevents import cycles between the factory and the providers.

    from src.stores.llm.factory import get_llm_client
    from src.stores.llm.protocols import LLMRequest
"""
