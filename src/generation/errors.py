class ProviderError(RuntimeError):
    """Model service could not return a usable response within the request budget."""


class TruncatedOutputError(ProviderError):
    """The model exhausted its output budget; the partial draft must not be used."""
