"""`python -m lekto.composition train`: train the classifier from the confirmed documents, in
the foreground, and learn identifiers of contacts from them. The same training the worker runs
as a job (after enough confirmations, or `POST /classifier/train`). Running both at once costs
only time: one stores its model after the other."""

from lekto.composition.container import opened
from lekto.composition.errors import ConfigurationError
from lekto.composition.settings import Settings, named
from lekto.core.domain.classifier import ClassifierModel


async def run_training(settings: Settings) -> ClassifierModel:
    if settings.classifier_type == "none":
        raise ConfigurationError(
            f"{named('classifier_type')} is none: there is no classifier to train"
        )
    async with opened(settings) as (_, services):
        assert services.classifier is not None
        return await services.classifier.train()
