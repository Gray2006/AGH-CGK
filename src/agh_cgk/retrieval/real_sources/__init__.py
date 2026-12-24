"""Real retrieval sources (opt-in). Default CI uses mock KB only."""

from .sources import LocalCorpusRetriever, PollutionDataset, make_polluted_corpus

__all__ = ["LocalCorpusRetriever", "PollutionDataset", "make_polluted_corpus"]
