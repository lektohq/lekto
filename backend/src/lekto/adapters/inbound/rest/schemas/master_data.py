"""Contacts, document types, tags and fields. Why it is built so:
`.knowledge/architecture/lekto-reasons-rest-schemas.md`."""

from collections.abc import Sequence
from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, TypeAdapter

from lekto.adapters.inbound.limits import in_words
from lekto.adapters.inbound.rest.paths import logo_url
from lekto.adapters.inbound.rest.schemas.common import Name, NameIn, each_once
from lekto.adapters.inbound.rest.schemas.date_trigger import DateTriggerSchema
from lekto.adapters.inbound.rest.schemas.retention import (
    RETENTION_HELP,
    KeptForGood,
    RetentionBody,
    period_out,
)
from lekto.adapters.inbound.schemas import (
    FieldJson,
    MoneyValue,
    PeriodValue,
    ReasonOut,
    RequestBody,
    ResponseBody,
    maybe,
)
from lekto.core.domain.appearance import MAX_ICON, ContactLogo, LogoSource, PaletteColor
from lekto.core.domain.fields import (
    MAX_CHOICES,
    MAX_FIELD_POSITION,
    MAX_FIELD_TEMPLATE,
    MAX_TYPE_FIELDS,
    FieldDefinition,
    FieldType,
    template_key,
)
from lekto.core.domain.first_runs import Verdict
from lekto.core.domain.identifiers import (
    MAX_IDENTIFIER_VALUE,
    MAX_IDENTIFIERS,
    IdentifierKind,
    IdentifierSource,
)
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.master_data import (
    MAX_ALIASES,
    MAX_DESCRIPTION,
    MAX_GROUPS,
    MAX_TITLE_PATTERN,
    MAX_TOPICS,
    Assignment,
    Contact,
    DocumentType,
    Tag,
    TagScope,
)
from lekto.core.domain.tag_tree import MAX_LEVELS, TagTree
from lekto.core.domain.template_fields import Cause
from lekto.core.domain.validation import MAX_NAME, MAX_REFERENCES
from lekto.core.ports.images import LOGO_SIZE
from lekto.core.services.automation import FieldValue, FieldValues
from lekto.core.services.master_data import ValuedDocuments
from lekto.core.services.template_fields import (
    COMPUTED_SHOWN,
    MAX_PREVIEW,
    ComputedValue,
    SwitchPreview,
)


class MasterDataOut(ResponseBody):
    id: UUID
    name: str = Field(examples=["ACME Energy"])
    created_at: datetime
    document_count: int | None = Field(
        default=None,
        description=(
            "With `document_counts`: how many documents within the caller's reach (with "
            "`all_users`, every document) have it; for a field, a value for it."
        ),
    )


Aliases = Annotated[
    list[Name],
    Field(
        max_length=MAX_ALIASES,
        description=(
            "Other names the contact is written as in documents. Unique across contacts, "
            "together with the names; lekto also learns them when a contact is chosen in the "
            "review."
        ),
        examples=[["ACME Energy Services GmbH"]],
    ),
]


class IdentifierIn(RequestBody):
    """Written as in documents; lekto stores it normalised (an IBAN without spaces, a domain
    without `www.`)."""

    model_config = ConfigDict(
        json_schema_extra={"examples": [{"kind": "customer_number", "value": "1234-5678"}]},
    )

    kind: IdentifierKind
    value: str = Field(
        min_length=1, max_length=MAX_IDENTIFIER_VALUE, examples=["DE89 3704 0044 0532 0130 00"]
    )
    topic_id: UUID | None = Field(
        default=None,
        description="One of the contact's topics it points to (a personnel number to work): "
        "found in a document, it is evidence for the contact and the topic. Not for a rejected "
        "one.",
    )
    user_id: UUID | None = Field(
        default=None,
        description="The user a customer, contract or personnel number belongs to (Erika's "
        "contract): found in a document, it is hard evidence for whose it is. Not for other "
        "kinds, not for a rejected one.",
    )


class IdentifierAttach(IdentifierIn):
    """An identifier attached to a contact, as found on a document."""

    from_document_id: UUID | None = Field(
        default=None,
        description=(
            "The document it is attached from, in its review: the documents waiting for a "
            "person whose contact is open and that show it are judged again (the worker "
            "processes them again from the judge, without asking the language model), except "
            "this one, which the person reviewing it decides."
        ),
    )


class IdentifierOut(ResponseBody):
    kind: IdentifierKind
    value: str = Field(examples=["DE89370400440532013000"])
    source: IdentifierSource = Field(
        description="`manual`: entered by hand (by an admin, or by the user it names); "
        "`learned`: found by training in confirmed documents of only this contact; "
        "`rejected`: learned, then rejected by an admin or declined by the user it named (does "
        "not count, and training does not learn it again)."
    )
    topic_id: UUID | None = Field(
        description="The topic of the contact it points to; a learned one points to a topic "
        "only if all the confirmed documents it stands in carry it."
    )
    user_id: UUID | None = Field(
        default=None,
        description="The user a customer, contract or personnel number belongs to: entered by "
        "hand, or found by training when all its documents are surely theirs alone.",
    )


Identifiers = Annotated[
    list[IdentifierIn],
    Field(
        max_length=MAX_IDENTIFIERS,
        description=(
            "Values the contact's documents carry: a customer or contract number, the "
            "personnel number at an employer (without leading zeros), the domain of its e-mail "
            "and web addresses. Unique across contacts; found in a document, they are evidence "
            "for the contact. The identifiers entered by hand: a learned one given here becomes "
            "one entered by hand."
        ),
    ),
]

Rejected = Annotated[
    list[IdentifierIn],
    Field(
        max_length=MAX_IDENTIFIERS,
        description="The rejected identifiers: a learned one given here no longer counts, and "
        "training does not learn it again; one left out may be learned again.",
    ),
]


Icon = Annotated[
    str,
    Field(
        max_length=MAX_ICON,
        pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$",
        description=(
            "The name of a Lucide icon (lucide.dev), as `heart-pulse`. Only the form is "
            "checked; clients show a stand-in for a name they do not know. Null removes it."
        ),
        examples=["receipt-euro"],
    ),
]
Color = Annotated[
    str,
    Field(
        pattern=rf"^({'|'.join(PaletteColor)}|#[0-9a-fA-F]{{6}})$",
        description=(
            f"One of the {in_words(len(PaletteColor))} colours of the palette, which clients tune "
            "for light and dark "
            "themes, or an own colour as `#rrggbb` (stored in lower case; clients mix it with "
            "their background and text colours). Null removes it."
        ),
        examples=["teal", "#b45309"],
    ),
]

Description = Annotated[
    str,
    Field(
        max_length=MAX_DESCRIPTION,
        description="What belongs to the type, for the language model; empty removes it.",
        examples=["Gehaltsabrechnung, Entgeltbescheinigung, Verdienstnachweis"],
    ),
]
FieldDescription = Annotated[
    str,
    Field(
        max_length=MAX_DESCRIPTION,
        description="What belongs in the field, for the language model; empty removes it.",
        examples=["Gesamtbrutto des Monats, nicht das Grundgehalt; steht als Gesamt-Brutto"],
    ),
]


FieldTemplate = Annotated[
    str,
    Field(
        min_length=1,
        max_length=MAX_FIELD_TEMPLATE,
        description=(
            "With `assignment` `template`: what Lekto computes the value from, a template as a "
            "rule's (`SetFieldAction.value`) that also sees `series.previous`, the document "
            "before in its series, and `related.<type>` (the newest related document of the "
            "type whose key is `<type>`) and `related_list.<type>` (all of them); each as a "
            "template sees the document itself, without facts. Every reader of the document "
            "reads its value, so it sees no resubmission (`resubmission`, `resubmission_note`), "
            "of no document. Checked when saved: unknown values, a resubmission among them "
            "(422), and template fields that read each other in a cycle (422)."
        ),
        examples=["{{ document_date | shift: '14 days' }}"],
    ),
]
_ASSIGNMENT = (
    "`auto`: the language model reads it; `manual`: set by hand only, never asked of the model "
    "(a required one keeps the document open until a person sets it); `template`: Lekto "
    "computes it from `template` whenever what it reads changes, and nothing else sets it "
    "(a required one computed empty keeps a new document open)."
)


TitlePattern = Annotated[
    str,
    Field(
        max_length=MAX_TITLE_PATTERN,
        description=(
            "The title of the type's documents: a template as a rule's title "
            "(`SetTitleAction.template`), with the fields of the type. A rule of the type "
            "carries it out (`RuleOut.managed_by_document_type_id`, read-only): it replaces "
            "the language model's title and gives way to another rule that sets the title. A "
            "document missing a value it writes keeps the model's title."
        ),
        examples=["Lohn {{ document_date | date: '%Y-%m' }} {{ field.la_brutto }}"],
    ),
]


def _groups(scope: str) -> object:
    return Field(
        max_length=MAX_GROUPS,
        description=(
            f"The {scope} groups it is in (tags of scope `{scope.replace(' ', '_')}`); its "
            "documents inherit them. A group set with one below it leaves the one below."
        ),
    )


ContactGroups = Annotated[list[UUID], _groups("contact")]
TypeGroups = Annotated[list[UUID], _groups("document type")]
ContactTopics = Annotated[
    list[UUID],
    Field(
        max_length=MAX_TOPICS,
        description=(
            "The topics it enables (tags of scope `topic`): its documents carry one of them at "
            "most, and its identifiers may point to one. Taking one away is a conflict (409) "
            "while a document of the contact carries it; its identifiers lose it."
        ),
    ),
]


FromDocument = Annotated[
    UUID | None,
    Field(
        description=(
            "The document it is made from, in its review: the documents waiting for a person "
            "that proposed its name, or (a contact's) show one of its identifiers while their "
            "contact is open, are judged again (the worker processes them again from the judge, "
            "without asking the language model), except this one, which the person reviewing it "
            "decides."
        ),
    ),
]


FromProposal = Annotated[
    UUID | None,
    Field(
        description=(
            "The proposal it is made from (`GET /proposals`), of its kind (422 otherwise; 404 "
            "for who may not create its kind), not done (409, `proposal_decided`), also under "
            "another name: it is done, as the open "
            "proposal of the same name regardless of case is anyway, and the worker sets it in "
            "their documents where they hold none of the kind, as a change of who proposed it "
            "there."
        ),
    ),
]


class ContactCreate(NameIn):
    """`identifiers` and `topic_ids` need the right to maintain contacts (`manage:contacts`;
    403 without it)."""

    model_config = ConfigDict(
        json_schema_extra={"examples": [{"name": "ACME Energy", "aliases": ["ACME Strom"]}]},
    )

    aliases: Aliases = Field(default_factory=list)
    identifiers: Identifiers = Field(default_factory=list)
    group_ids: ContactGroups = Field(default_factory=list)
    topic_ids: ContactTopics = Field(default_factory=list)
    from_document_id: FromDocument = None
    from_proposal_id: FromProposal = None


class ContactPatch(RequestBody):
    """Fields left out stay; `aliases` replaces all aliases, `identifiers` those entered by
    hand and `rejected_identifiers` the rejected ones; for someone who is no admin, those they
    do not see (`GET /contacts/{id}`) stay. A value another contact learned or rejected moves
    here; one another contact entered by hand is a conflict (409). With `version`, only the
    contact as read changes."""

    model_config = ConfigDict(
        extra="forbid", json_schema_extra={"examples": [{"aliases": ["ACME Strom"]}]}
    )

    name: Name | None = None
    aliases: Aliases | None = None
    identifiers: Identifiers | None = None
    rejected_identifiers: Rejected | None = None
    group_ids: ContactGroups | None = None
    topic_ids: ContactTopics | None = None
    version: int | None = Field(
        default=None,
        ge=1,
        description="The contact's `version` as read: if it changed since (someone else, a "
        "confirmation that taught it an alias, a logo fetched), nothing changes (409, reason "
        "`contact_changed_meanwhile`), and the parts given do not replace what changed "
        "meanwhile. Left out: no check.",
    )


class LogoOut(ResponseBody):
    source: LogoSource = Field(
        description="`uploaded` by an admin (a fetched one never replaces it) or `fetched` "
        "from the contact's website."
    )
    domain: str | None = Field(
        description="Of a fetched one: the domain whose website it came from.",
        examples=["acme-energy.example"],
    )
    stored_at: datetime
    url: str = Field(
        description=f"Where to get it (`GET /contacts/{{id}}/logo`, WebP up to {LOGO_SIZE} px), "
        "with its "
        "version: a new logo has a new URL, so it may be cached.",
        examples=["/api/v1/contacts/01999d5e-1111-7c1e-b6a3-2f4d5e6f7a8b/logo?v=1792200000000000"],
    )

    @classmethod
    def of(cls, contact: Contact, logo: ContactLogo) -> LogoOut:
        version = int(logo.stored_at.timestamp() * 1_000_000)
        return cls(
            source=logo.source,
            domain=logo.domain,
            stored_at=logo.stored_at,
            url=logo_url(contact.id, version),
        )


class LogoFailureOut(ResponseBody):
    domains: list[str] = Field(
        description="The domains whose website had no logo that fits, sorted.",
        examples=[["acme-energy.example"]],
    )
    failed_at: datetime = Field(description="When the last of them failed.")


class ContactOut(MasterDataOut):
    aliases: list[str] = Field(examples=[["ACME Strom"]])
    identifiers: list[IdentifierOut] = Field(
        description="Entered, learned and rejected identifiers, in this order, as far as the "
        "caller sees them: admins all; anyone else those entered by hand that name nobody, the "
        "numbers that name them, and the learned ones of the spaces they are a member of; "
        "rejected ones only admins."
    )
    group_ids: list[UUID] = Field(description="The contact groups it is in.")
    topic_ids: list[UUID] = Field(description="The topics it enables.")
    logo: LogoOut | None = Field(description="Its logo; without one, clients show initials.")
    logo_failure: LogoFailureOut | None = Field(
        description="The domains whose website had no logo that fits; they are tried again "
        "only when an admin asks (`POST /contacts/{id}/logo/fetch`), another domain at once."
    )
    version: int = Field(
        description="Goes up with every change of the contact; `PATCH` takes it as `version` "
        "to change only the contact as read."
    )

    @classmethod
    def of(cls, item: Contact) -> ContactOut:
        return cls(
            id=item.id,
            name=item.name,
            aliases=item.aliases,
            identifiers=[
                IdentifierOut(
                    kind=entry.kind,
                    value=entry.value,
                    source=entry.source,
                    topic_id=entry.topic_id,
                    user_id=entry.user_id,
                )
                for entry in item.identifiers
            ],
            group_ids=sorted(item.group_ids),
            topic_ids=sorted(item.topic_ids),
            version=item.version,
            logo=None if item.logo is None else LogoOut.of(item, item.logo),
            logo_failure=(
                None
                if item.logo_failure is None
                else LogoFailureOut(
                    domains=sorted(item.logo_failure.domains),
                    failed_at=item.logo_failure.failed_at,
                )
            ),
            created_at=item.created_at,
        )


class FieldAssignmentIn(BaseModel):
    """A field of a document type, from the type."""

    model_config = ConfigDict(extra="forbid")

    field_id: UUID
    required: bool = False


def _fields_once(fields: list[FieldAssignmentIn]) -> list[FieldAssignmentIn]:
    """`fields` unchanged, if no field stands twice (`each_once`)."""
    return each_once(fields, lambda item: item.field_id, "field")


TypeFields = Annotated[
    list[FieldAssignmentIn], Field(max_length=MAX_TYPE_FIELDS), AfterValidator(_fields_once)
]
"""The fields of a document type besides the global ones, each once."""


class DocumentTypeCreate(NameIn):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"name": "Pay slip", "description": "Entgeltbescheinigung"}]
        },
    )

    description: Description | None = None
    title_pattern: TitlePattern | None = Field(
        default=None,
        description="May name the global fields and those in `fields`. Needs the right to "
        "maintain types (`manage:document_types`; 403 without it).",
    )
    group_ids: TypeGroups = Field(default_factory=list)
    icon: Icon | None = None
    relation_target: bool = Field(
        default=False,
        description="Documents refer to those of the type (a contract, a policy) by a contract "
        "or customer number they share; without it such a number connects no documents.",
    )
    retention: RetentionBody | None = Field(
        default=None,
        description=RETENTION_HELP
        + " Needs the right to maintain types (`manage:document_types`; 403 without it).",
    )
    fields: TypeFields = Field(
        default_factory=list,
        description="The fields of the type besides the global ones, each once, required or "
        "optional: set with it in one transaction (as `PUT /document-types/{id}/fields`, with "
        "its right `manage:fields`; 403 without it).",
    )
    from_document_id: FromDocument = None
    from_proposal_id: FromProposal = None


class DocumentTypePatch(RequestBody):
    """What is left out stays; a `description`, `title_pattern` or `retention` of null (the first
    two: or empty) removes it. All of the change or nothing is made. Another `retention` or other
    `group_ids` compute the retention dates of its documents anew, in the background."""

    model_config = ConfigDict(
        extra="forbid", json_schema_extra={"examples": [{"description": "Entgeltbescheinigung"}]}
    )

    name: Name | None = None
    description: Description | None = None
    title_pattern: TitlePattern | None = None
    group_ids: TypeGroups | None = None
    icon: Icon | None = None
    relation_target: bool | None = None
    retention: RetentionBody | None = Field(default=None, description=RETENTION_HELP)
    fields: TypeFields | None = Field(
        default=None,
        description="The fields of the type besides the global ones, each once, required or "
        "optional: exactly these from now on, set with the rest in one transaction (as `PUT "
        "/document-types/{id}/fields`, with its right `manage:fields`; 403 without it). The "
        "`title_pattern` given with them may name them.",
    )


class DocumentTypeOut(MasterDataOut):
    key: str = Field(
        description="The type in the templates of template fields (`related.<key>`, "
        "`related_list.<key>`): made from its name as a field's key is.",
        examples=["entgeltbescheinigung"],
    )
    description: str | None = Field(examples=["Entgeltbescheinigung"])
    title_pattern: str | None = Field(examples=["Lohn {{ document_date | date: '%Y-%m' }}"])
    group_ids: list[UUID] = Field(description="The document type groups it is in.")
    icon: str | None = Field(description="The name of a Lucide icon.", examples=["receipt"])
    relation_target: bool = Field(
        description="Documents refer to those of the type (a contract, a policy) by a contract "
        "or customer number they share; without it such a number connects no documents."
    )
    retention: DateTriggerSchema | KeptForGood | None = Field(description=RETENTION_HELP)

    @classmethod
    def of(cls, item: DocumentType) -> DocumentTypeOut:
        return cls(
            id=item.id,
            name=item.name,
            key=template_key(item.name),
            description=item.description,
            title_pattern=item.title_pattern,
            group_ids=sorted(item.group_ids),
            icon=item.icon,
            relation_target=item.relation_target,
            retention=period_out(item.retention),
            created_at=item.created_at,
        )


TagAssignment = Annotated[
    Assignment,
    Field(
        description="`auto`: the classification proposes and sets it (document tags and "
        "topics); `manual`: only a person or a rule sets it (a status such as 'to pay'). Groups "
        "are always `manual`."
    ),
]
Shown = Annotated[
    bool,
    Field(
        description="Whether documents show it (the chips of lists and the document; filters, "
        "search, rules and templates see it either way). Default: on for document tags and "
        "topics, off for groups."
    ),
]


class TagCreate(NameIn):
    __doc__ = f"""Names are unique per scope. `parent_id`: a tag of the same scope; at most
    {in_words(MAX_LEVELS)} levels. `assignment` and `shown` follow the scope unless given."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {"name": "Health insurance", "parent_id": "01999d5e-2222-7c1e-b6a3-2f4d5e6f7a8b"},
                {"name": "Insurer", "scope": "contact"},
            ]
        },
    )

    scope: TagScope = Field(
        default=TagScope.DOCUMENT,
        description="`document`: a tag of documents; `contact`: a contact group; "
        "`document_type`: a type group; `topic`: a topic, enabled at contacts, one per "
        "document at most. Fixed once the tag exists.",
    )
    parent_id: UUID | None = None
    assignment: TagAssignment | None = None
    shown: Shown | None = None
    icon: Icon | None = None
    color: Color | None = None
    retention: RetentionBody | None = Field(
        default=None,
        description=RETENTION_HELP + " Only a document tag or a type group (`document_type`), "
        "with the right to maintain its kind (`manage:tags`, `manage:document_types`; 403 "
        "without it).",
    )
    from_proposal_id: FromProposal = Field(
        default=None, description="Only for a document tag (422 otherwise)."
    )


class TagPatch(RequestBody):
    """Fields left out stay; a `parent_id` of null makes it a top-level tag, a `retention` of
    null removes the period. The scope stays. Another `retention` or `parent_id` of a document
    tag or a type group computes the retention dates of its documents anew, in the
    background."""

    model_config = ConfigDict(
        extra="forbid", json_schema_extra={"examples": [{"parent_id": None, "shown": False}]}
    )

    name: Name | None = None
    parent_id: UUID | None = None
    assignment: TagAssignment | None = None
    shown: Shown | None = None
    icon: Icon | None = None
    color: Color | None = None
    closed: bool | None = Field(
        default=None,
        description=(
            "`true` closes a document tag (a season or a project that is over), `false` opens it "
            "again; see `closed_at`."
        ),
    )
    retention: RetentionBody | None = Field(
        default=None,
        description=RETENTION_HELP + " Only a document tag or a type group (`document_type`).",
    )


class TagOut(MasterDataOut):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "id": "01999d5e-2223-7c1e-b6a3-2f4d5e6f7a8b",
                    "name": "Health insurance",
                    "scope": "document",
                    "parent_id": "01999d5e-2222-7c1e-b6a3-2f4d5e6f7a8b",
                    "path": ["Insurance", "Health insurance"],
                    "assignment": "auto",
                    "shown": True,
                    "icon": "heart-pulse",
                    "color": "pink",
                    "closed_at": None,
                    "closed": False,
                    "retention": None,
                    "created_at": "2026-01-10T09:00:00Z",
                }
            ]
        }
    )

    scope: TagScope
    parent_id: UUID | None
    path: list[str] = Field(
        description="The names from the top-level tag down to its own; documents show the "
        "last, its path tells where it stands."
    )
    assignment: TagAssignment
    shown: Shown
    icon: str | None = Field(description="The name of a Lucide icon.")
    color: str | None = Field(description="A colour of the palette or `#rrggbb`.")
    closed_at: datetime | None = Field(
        description=(
            "When a person closed it, a document tag of a season or a project that is over: it "
            "stays on its documents, in the search and in the rules, the classification no "
            "longer proposes it, and the web UI hides it but in the document view and the "
            "master data. Null while it is open."
        )
    )
    closed: bool = Field(
        description="Whether it counts as closed: closed itself, or below a closed tag."
    )
    retention: DateTriggerSchema | KeptForGood | None = Field(
        description=RETENTION_HELP + " Only a document tag or a type group."
    )
    document_count: int | None = Field(
        default=None,
        description=(
            "With `document_counts`: how many documents within the caller's reach (with "
            "`all_users`, every document) it stands for: those with it or a tag below it, each "
            "once; for a group, those whose contact (type) is in it or a group below it; for a "
            "topic, those with it or a topic below it."
        ),
    )
    contact_count: int | None = Field(
        default=None,
        description=(
            "With `document_counts`, for a contact group or a topic (else null): how many "
            "contacts are in it or a group below it (enable it or a topic below it), each once."
        ),
    )
    document_type_count: int | None = Field(
        default=None,
        description=(
            "With `document_counts`, for a type group (else null): how many document types are "
            "in it or a group below it, each once."
        ),
    )

    @classmethod
    def of(cls, item: Tag, tree: TagTree) -> TagOut:
        path = tree.path(item.id) if item.id in tree else [item.name]
        return cls(
            id=item.id,
            name=item.name,
            scope=item.scope,
            parent_id=item.parent_id,
            path=path,
            assignment=item.assignment,
            shown=item.shown,
            icon=item.icon,
            color=item.color,
            closed_at=item.closed_at,
            closed=item.id in tree.closed,
            retention=period_out(item.retention),
            created_at=item.created_at,
        )


Required = Annotated[
    bool,
    Field(
        description="A global field: whether every document needs a value (read by the model, "
        "or entered by hand for a field set by hand)."
    ),
]
Position = Annotated[
    int,
    Field(
        ge=-MAX_FIELD_POSITION,
        le=MAX_FIELD_POSITION,
        description="Where the field stands among the fields: smaller first, the same by name.",
    ),
]
RequiredTypes = Annotated[
    list[UUID],
    Field(
        max_length=MAX_REFERENCES,
        description=(
            "A typed field: the document types (of its own) it is required for; for the others "
            "it is optional. Extraction must find a required field; an optional one may stay "
            "empty, but a value it gives must be shown by the text."
        ),
    ),
]


class FieldCreate(RequestBody):
    """A template field (`assignment: template`) needs the right to maintain fields
    (`manage:fields`; 403 without it)."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "name": "LA_Brutto",
                    "data_type": "amount",
                    "document_type_ids": ["01999d5e-3333-7c1e-b6a3-2f4d5e6f7a8b"],
                    "description": "Gesamtbrutto des Monats, nicht das Grundgehalt",
                }
            ]
        },
    )

    name: Name
    data_type: FieldType
    document_type_ids: list[UUID] | None = Field(
        default=None,
        max_length=MAX_REFERENCES,
        description="null: global; otherwise only for these document types.",
    )
    choices: list[Annotated[str, Field(min_length=1, max_length=MAX_NAME)]] = Field(
        default_factory=list, max_length=MAX_CHOICES, description="For `choice` only."
    )
    required: Required = False
    required_document_type_ids: RequiredTypes = Field(default_factory=list)
    description: FieldDescription | None = None
    assignment: Assignment = Field(default=Assignment.AUTO, description=_ASSIGNMENT)
    template: FieldTemplate | None = None
    position: Position = 0


class FieldPatch(RequestBody):
    """Fields left out stay; a `description` of null or empty removes it. The data type
    cannot change."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"name": "Payment method", "choices": ["Card", "Transfer", "Cash"]}]
        },
    )

    name: Name | None = None
    choices: list[Annotated[str, Field(min_length=1, max_length=MAX_NAME)]] | None = Field(
        default=None,
        max_length=MAX_CHOICES,
        description="All choices; removing one that documents use is a conflict (409).",
    )
    document_type_ids: list[UUID] | None = Field(
        default=None,
        max_length=MAX_REFERENCES,
        description=(
            "null: global. Narrowing is a conflict (409) while documents outside the new scope "
            "have values; the types it is required for narrow with it."
        ),
    )
    required: Required | None = None
    required_document_type_ids: RequiredTypes | None = None
    description: FieldDescription | None = None
    assignment: Assignment | None = Field(
        default=None,
        description=_ASSIGNMENT
        + " Switched to `template` (409 while a rule sets the field), or with a new template "
        "or scope, a job computes it anew on every document it applies to; switched back, the "
        "values stay.",
    )
    template: FieldTemplate | None = Field(
        default=None, description="Left out: as it is; for a field computed from a template."
    )
    position: Position | None = None


class FieldOut(ResponseBody):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "id": "01999d5e-4444-7c1e-b6a3-2f4d5e6f7a8b",
                    "name": "Amount",
                    "key": "amount",
                    "data_type": "amount",
                    "document_type_ids": None,
                    "choices": [],
                    "required": False,
                    "required_document_type_ids": [],
                    "description": "Gesamtbrutto des Monats, nicht das Grundgehalt",
                    "assignment": "auto",
                    "position": 0,
                    "created_at": "2026-01-10T09:00:00Z",
                }
            ]
        }
    )

    id: UUID
    name: str
    key: str = Field(
        description="The field in templates of rules, title patterns and template fields: "
        "`field.<key>`, from the name (lower case, umlauts as ae/oe/ue, anything else `_`)"
    )
    data_type: FieldType
    document_type_ids: list[UUID] | None
    choices: list[str]
    required: Required
    required_document_type_ids: RequiredTypes
    description: str | None
    assignment: Assignment = Field(description=_ASSIGNMENT)
    template: str | None = Field(
        default=None, description="What Lekto computes it from; null unless `template`."
    )
    position: Position
    created_at: datetime
    document_count: int | None = Field(
        default=None,
        description=(
            "With `document_counts`: how many documents within the caller's reach (with "
            "`all_users`, every document) have it; for a field, a value for it."
        ),
    )

    @classmethod
    def of(cls, item: FieldDefinition) -> FieldOut:
        return cls(
            id=item.id,
            name=item.name,
            key=item.key,
            data_type=item.data_type,
            document_type_ids=(
                None if item.document_type_ids is None else sorted(item.document_type_ids)
            ),
            choices=list(item.choices),
            required=item.required,
            required_document_type_ids=sorted(item.required_types),
            description=item.description,
            assignment=item.assignment,
            template=item.template,
            position=item.position,
            created_at=item.created_at,
        )


class FieldRecomputeOut(ResponseBody):
    documents: int = Field(
        description="How many documents the field applies to, the job's: of all users with "
        "`admin:count_all`, else those within the caller's reach."
    )


class FieldSwitchIn(RequestBody):
    model_config = ConfigDict(
        json_schema_extra={"examples": [{"template": "{{ document_date | shift: '14 days' }}"}]},
    )

    template: FieldTemplate


class FieldDocumentCountOut(ResponseBody):
    total: int = Field(description="How many documents have a value for the field.")
    trashed: int = Field(description="How many of them lie in the trash.")

    @classmethod
    def of(cls, item: ValuedDocuments) -> FieldDocumentCountOut:
        return cls(total=item.total, trashed=item.trashed)


class FieldSwitchOut(ResponseBody):
    """What computing the field from `template` would do to the values it has."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {"documents": 312, "checked": 312, "changed": 41, "emptied": 7, "by_person": 3}
            ]
        }
    )

    documents: int = Field(
        description="The documents with a value for the field: of all users with "
        "`admin:count_all`, else those within the caller's reach."
    )
    checked: int = Field(
        description=f"How many of them were computed: at most {MAX_PREVIEW}; the counts below "
        "are of these."
    )
    changed: int = Field(description="Their value would change.")
    emptied: int = Field(
        description="Their value would go: the template misses a value, fails or writes what "
        "the field cannot read."
    )
    by_person: int = Field(description="Their value was set or corrected by a person.")

    @classmethod
    def of(cls, item: SwitchPreview) -> FieldSwitchOut:
        return cls(
            documents=item.documents,
            checked=item.checked,
            changed=item.changed,
            emptied=item.emptied,
            by_person=item.by_person,
        )


class FieldAssignmentsIn(RequestBody):
    """The fields of a document type, global ones aside."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "fields": [
                        {"field_id": "01999d5e-4444-7c1e-b6a3-2f4d5e6f7a8b", "required": True},
                        {"field_id": "01999d5e-5555-7c1e-b6a3-2f4d5e6f7a8b", "required": False},
                    ]
                }
            ]
        },
    )

    fields: TypeFields = Field(description="Each field once.")


class FieldValueOut(ResponseBody):
    """A value the automation read for the field, and what a person made of it."""

    document_id: UUID
    title: str
    document_date: date | None
    verdict: Verdict = Field(
        description=(
            "`taken`: the person kept it; `accepted`: they took the suggestion; `corrected`: "
            "they chose another or none; `added`: the automation read nothing."
        )
    )
    decided_at: datetime
    read: FieldJson | None = Field(
        description="What the automation read: its value or its suggestion; none: nothing."
    )
    kept: FieldJson | None = Field(description="What the person kept; none: no value.")
    quote: str | None = Field(description="The passage the language model quoted for it.")

    @classmethod
    def of(cls, value: FieldValue) -> FieldValueOut:
        verdict, document = value.verdict, value.document
        return cls(
            document_id=document.id,
            title=document.title,
            document_date=document.document_date,
            verdict=verdict.verdict,
            decided_at=verdict.decided_at,
            read=_json(verdict.read),
            kept=_json(verdict.kept),
            quote=verdict.quote,
        )


class FieldValuesOut(ResponseBody):
    since: datetime = Field(description="The values are those decided since then.")
    counts: dict[Verdict, int] = Field(
        description=(
            "The verdicts on the field by kind; those decided before its first run stopped "
            "left out."
        )
    )
    latest: list[FieldValueOut] = Field(
        description=(
            "The latest values on documents within the caller's reach, newest first; verdicts "
            "older than the keeping of values have none."
        )
    )

    @classmethod
    def of(cls, values: FieldValues) -> FieldValuesOut:
        return cls(
            since=values.since,
            counts=dict(values.counts),
            latest=[FieldValueOut.of(value) for value in values.latest],
        )


class ComputedSourceOut(ResponseBody):
    """The document whose change a computation followed."""

    document_id: UUID
    title: str


class ComputedValueOut(ResponseBody):
    """A value Lekto computed for a template field: the latest on its document."""

    document_id: UUID
    title: str
    document_date: date | None
    value: FieldJson | None = Field(description="What Lekto wrote; none: the field became empty.")
    computed_at: datetime
    cause: Cause = Field(
        description=(
            "Why: `intake` while the document was processed; `change` a person changed it "
            "(`changed`); `update` it changed otherwise (moved, restored, by a rule applied on "
            "request or an action on many documents); `follow` a document it reads changed "
            "(`source`); `template` the field's template was saved; `recompute` an admin "
            "computed the field anew; `space` the members of a space changed."
        )
    )
    changed: list[str] = Field(
        description="With `change`: what the person changed: `title`, `contact`, "
        "`document_type`, `topic`, `tags`, `document_date`, a field as `field:<id>`."
    )
    source: ComputedSourceOut | None = Field(
        description="With `follow`: the document whose change it followed, if the caller may "
        "read it."
    )
    empty: ReasonOut | None = Field(
        description="Why an empty one is empty: its template misses a value "
        "(`template_field_missing`) or failed (`template_field_failed`)."
    )

    @classmethod
    def of(cls, item: ComputedValue) -> ComputedValueOut:
        document, source = item.document, item.source
        return cls(
            document_id=document.id,
            title=document.title,
            document_date=document.document_date,
            value=_json(item.value),
            computed_at=item.at,
            cause=item.cause,
            changed=list(item.changed),
            source=None
            if source is None
            else ComputedSourceOut(document_id=source.id, title=source.title),
            empty=maybe(ReasonOut.of, item.empty),
        )


class FieldComputedOut(ResponseBody):
    latest: list[ComputedValueOut] = Field(
        description=f"The latest {COMPUTED_SHOWN} values on documents within the caller's "
        "reach, newest first, each document once."
    )

    @classmethod
    def of(cls, items: Sequence[ComputedValue]) -> FieldComputedOut:
        return cls(latest=[ComputedValueOut.of(item) for item in items])


_FIELD_JSON: TypeAdapter[str | bool | MoneyValue | PeriodValue] = TypeAdapter(FieldJson)


def _json(value: JsonValue) -> str | bool | MoneyValue | PeriodValue | None:
    return maybe(_FIELD_JSON.validate_python, value)
