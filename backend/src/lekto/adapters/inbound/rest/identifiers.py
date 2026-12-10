"""`/identifiers/open`: the identifiers no person has confirmed, and decisions about them;
`/identifiers/refs`: the references that name a value in an address; `/fact-kinds`: the kinds
of facts and what each does."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from pydantic import BaseModel, Field

from lekto.adapters.inbound.limits import in_words
from lekto.adapters.inbound.rest.auth import (
    ANY,
    PROTECTED,
    READS,
    Authenticated,
    CurrentUser,
    MarkedRoute,
    area,
    right,
)
from lekto.adapters.inbound.rest.context import ApiContext, Context
from lekto.adapters.inbound.rest.params import ADMINS_ONLY
from lekto.adapters.inbound.rest.problems import problem_responses
from lekto.adapters.inbound.rest.schemas.open_identifiers import (
    OpenCountsOut,
    OpenDecisionsIn,
    OpenDetailOut,
    OpenPageOut,
    OpenSearchIn,
    OutcomeOut,
    PlaceOut,
    PlacesOut,
)
from lekto.adapters.inbound.rest.schemas.refs import MAX_REF, RefIn, RefOut, opened, seal
from lekto.adapters.inbound.schemas import MAX_POSITION
from lekto.core.domain.identifiers import (
    TYPES,
    Capability,
    IdentifierKind,
    normalise_identifier,
)
from lekto.core.domain.open_identifiers import OpenSource
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.ports.repository import PAGE_LIMIT, PAGE_SIZE
from lekto.core.services.places import PLACES

MASTER_DATA_AREA = area(TokenRight.MASTER_DATA_READ, TokenRight.MASTER_DATA_WRITE)
router = APIRouter(
    route_class=MASTER_DATA_AREA,
    prefix="/identifiers/open",
    tags=["identifiers"],
    dependencies=PROTECTED,
)

_OPEN = (
    "Open are the identifiers no person has confirmed: those training learned at a contact "
    "(`learned`), and suggestions (`suggested`): an e-mail domain whose name fits the contact "
    "of its documents while it has none, an IBAN its documents give to a person. A person's "
    "value (a user's profile) is never open."
)


_LIST = (
    " The most documents first, then the newest. `recommended` keeps those whose documents "
    "recommend confirming or rejecting them (`recommendation`)."
)


class _Listing:
    """The query parameters of the list, shared by `GET` and the search."""

    def __init__(
        self,
        source: OpenSource | None = None,
        kind: IdentifierKind | None = None,
        recommended: bool = False,
        offset: Annotated[int, Query(ge=0, le=MAX_POSITION)] = 0,
        limit: Annotated[int, Query(ge=0, le=PAGE_LIMIT)] = PAGE_SIZE,
    ) -> None:
        self.source, self.kind, self.recommended = source, kind, recommended
        self.offset, self.limit = offset, limit

    async def page(self, user: Actor, context: ApiContext, words: str | None) -> OpenPageOut:
        page = await context.open_identifiers.page(
            user,
            source=self.source,
            kind=self.kind,
            words=words,
            recommended=self.recommended,
            offset=self.offset,
            limit=self.limit,
        )
        return OpenPageOut.of(page, context.refs)


Listing = Annotated[_Listing, Depends()]


@router.get(
    "",
    summary="The open identifiers",
    description=ADMINS_ONLY
    + " "
    + _OPEN
    + _LIST
    + " To find words: `POST /identifiers/open/search`.",
    response_model=OpenPageOut,
    responses=problem_responses(401, 403, 422),
)
async def open_identifiers(user: CurrentUser, context: Context, listing: Listing) -> OpenPageOut:
    return await listing.page(user, context, None)


@router.post(
    "/search",
    openapi_extra=READS,
    summary="Find open identifiers by words",
    description=(ADMINS_ONLY + " The list of `GET` with the words of `q` in the body." + _LIST),
    response_model=OpenPageOut,
    responses=problem_responses(401, 403, 422),
)
async def search_open_identifiers(
    body: OpenSearchIn, user: CurrentUser, context: Context, listing: Listing
) -> OpenPageOut:
    return await listing.page(user, context, body.q)


@router.get(
    "/summary",
    summary="How many identifiers are open",
    description=ADMINS_ONLY + " " + _OPEN,
    response_model=OpenCountsOut,
    responses=problem_responses(401, 403),
)
async def open_summary(user: CurrentUser, context: Context) -> OpenCountsOut:
    return OpenCountsOut.of(await context.open_identifiers.summary(user))


@router.get(
    "/{kind}/{ref}",
    summary="An open identifier and where it stands",
    description=(
        ADMINS_ONLY + " The open identifier of `kind` with the value of `ref` (its `ref` in the "
        f"list) and where it stands in its {in_words(PLACES)} newest documents. 404 if it is not "
        "open, 422 "
        "for a reference that names no value of the kind."
    ),
    response_model=OpenDetailOut,
    responses=problem_responses(401, 403, 404, 422),
)
async def open_detail(
    user: CurrentUser,
    context: Context,
    kind: IdentifierKind,
    ref: Annotated[str, Path(max_length=MAX_REF)],
) -> OpenDetailOut:
    value = opened(context.refs, kind, ref)
    return OpenDetailOut.of(await context.open_identifiers.detail(user, kind, value), context.refs)


@router.post(
    "/decisions",
    summary="Confirm or reject open identifiers",
    description=(
        ADMINS_ONLY + " Each decision is a change of its contact on its own: confirming enters "
        "the identifier there by hand (a learned one keeps its topic and user), rejecting takes "
        "a learned one out or notes a suggested one rejected, so training does not learn it "
        "and Lekto does not suggest it again. One that cannot be done (no longer open, the "
        "contact unclear, another contact has it entered) says why in its outcome; the others "
        "are done all the same. A decision about a suggestion for a person's profile needs a "
        "session: with an API token its outcome is `session_needed_profile`. In the order "
        "given."
    ),
    response_model=list[OutcomeOut],
    responses=problem_responses(401, 403, 422),
)
async def decide_open(
    body: OpenDecisionsIn, principal: Authenticated, context: Context
) -> list[OutcomeOut]:
    outcomes = await context.open_identifiers.decide(
        principal.actor,
        [item.decision() for item in body.decisions],
        session=principal.session is not None,
    )
    return [OutcomeOut.of(outcome) for outcome in outcomes]


@router.post(
    "/recommended",
    summary="Confirm the open identifiers their documents recommend",
    description=(
        ADMINS_ONLY + " Confirms every open identifier whose `recommendation` is `confirm` "
        "(`to_confirm` of the list), each as a decision `confirm` of `POST /decisions`: one "
        "that cannot be done says why in its outcome, the others are done all the same. Never "
        "rejects. A suggestion for a person's profile needs a session."
    ),
    response_model=list[OutcomeOut],
    responses=problem_responses(401, 403),
)
async def confirm_recommended(principal: Authenticated, context: Context) -> list[OutcomeOut]:
    outcomes = await context.open_identifiers.confirm_recommended(
        principal.actor, session=principal.session is not None
    )
    return [OutcomeOut.of(outcome) for outcome in outcomes]


refs_router = APIRouter(
    route_class=MASTER_DATA_AREA,
    prefix="/identifiers/refs",
    tags=["identifiers"],
    dependencies=PROTECTED,
)


@refs_router.post(
    "",
    openapi_extra=READS,
    summary="The reference to a value",
    description=(
        "The reference to an identifier's value, for addresses that name it (the `fact` "
        "filter of the documents): the value goes in the body, the reference in the URL. "
        "The same value (normalised) always gives the same reference while the instance's "
        "secret key stays. 422 for a value that is none of its kind. A person's kinds (tax ID, "
        "social security, health insurance and child benefit numbers, personal e-mail "
        "addresses) only for admins (403), as the `fact` filter."
    ),
    response_model=RefOut,
    responses=problem_responses(401, 403, 422),
)
async def make_ref(body: RefIn, user: CurrentUser, context: Context) -> RefOut:
    await context.documents.check_referable(user, body.kind)
    value = normalise_identifier(body.kind, body.value)
    return RefOut(kind=body.kind, value=value, ref=seal(context.refs, body.kind, value))


@refs_router.get(
    "/{kind}/{ref}",
    summary="The value of a reference",
    description=(
        "To show what a reference names. Admins learn every value; anyone else only one they "
        "find elsewhere: a fact of a document within their reach (none a person rejected), an "
        "identifier of a contact as they see it, or one of their profile. 422 for a reference "
        "that names no value of the kind, or none of those: a reference from another user's "
        "address tells nothing. A person's kinds only for admins (403), as "
        "`POST /identifiers/refs`."
    ),
    response_model=RefOut,
    responses=problem_responses(401, 403, 422),
)
async def read_ref(
    kind: IdentifierKind,
    ref: Annotated[str, Path(max_length=MAX_REF)],
    user: CurrentUser,
    context: Context,
) -> RefOut:
    value = await context.documents.check_known(user, kind, lambda: opened(context.refs, kind, ref))
    return RefOut(kind=kind, value=value, ref=ref)


places_router = APIRouter(
    route_class=MASTER_DATA_AREA,
    prefix="/identifiers/places",
    tags=["identifiers"],
    dependencies=PROTECTED,
)


@places_router.get(
    "/{kind}/{ref}",
    summary="Where an identifier stands",
    description=(
        "The newest documents within the caller's reach that have the value of `ref` of `kind` "
        f"as a fact (none a person rejected), by document date, at most {in_words(PLACES)}: the "
        "text around "
        "it and each place their pages show it, the one the fact was read at as `own`. A "
        "person's kinds only for admins (403, as the `fact` filter); 422 for a reference that "
        "names no value of the kind."
    ),
    response_model=PlacesOut,
    responses=problem_responses(401, 403, 422),
)
async def identifier_places(
    kind: IdentifierKind,
    ref: Annotated[str, Path(max_length=MAX_REF)],
    user: CurrentUser,
    context: Context,
) -> PlacesOut:
    value = opened(context.refs, kind, ref)
    places = await context.documents.identifier_places(user, kind, value)
    return PlacesOut(places=[PlaceOut.of(place) for place in places])


class FactKindOut(BaseModel):
    """A kind of fact: what it does and whose it is."""

    kind: IdentifierKind
    capabilities: list[Capability] = Field(
        description=(
            "What it does: `identifies_contact` (tells the document's contact; a contact carries "
            "it), `names_target` (names what a series is about: a contract, meter, vehicle or "
            "employment), `links_documents` (the same value on several documents is one matter), "
            "`dates_document` (the day of another document), `of_person` (a person's alone)."
        )
    )
    contact: bool = Field(description="A contact's value may stand as it.")
    person: bool = Field(description="A person enters it in their profile.")
    person_only: bool = Field(
        description="A person's alone: only admins and that person see it, filter by it and "
        "write rules on it."
    )
    names_user: bool = Field(
        description="A contact's value may name the user it belongs to (a customer number)."
    )


kinds_router = APIRouter(
    route_class=MarkedRoute,
    prefix="/fact-kinds",
    tags=["identifiers"],
    dependencies=PROTECTED,
)


@kinds_router.get(
    "",
    openapi_extra=right(ANY),
    summary="The kinds of facts",
    description=(
        "Every kind of fact Lekto reads, in the catalog's order, with what it does and whose it "
        "is. Clients offer the kinds by these, never by a list of their own."
    ),
    response_model=list[FactKindOut],
    responses=problem_responses(401),
)
async def fact_kinds(principal: Authenticated) -> list[FactKindOut]:
    return [
        FactKindOut(
            kind=kind,
            capabilities=[item for item in Capability if item in kind_type.capabilities],
            contact=kind_type.for_contacts,
            person=kind_type.for_persons,
            person_only=kind_type.has(Capability.OF_PERSON),
            names_user=kind_type.names_user,
        )
        for kind, kind_type in TYPES.items()
    ]
