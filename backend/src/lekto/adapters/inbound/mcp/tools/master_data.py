"""The tools of the master data: contacts, document types, fields and tags, read only (master data
is changed in the web UI; `.knowledge/architecture/lekto-reasons-inbound.md`)."""

from collections.abc import Iterable
from typing import Annotated, Literal

from mcp.server.mcpserver import Context
from pydantic import BaseModel, Field

from lekto.adapters.inbound.context import ApiContext
from lekto.adapters.inbound.limits import listed
from lekto.adapters.inbound.mcp.names import Names
from lekto.adapters.inbound.mcp.output import compact
from lekto.adapters.inbound.mcp.registry import Tools, principal_of
from lekto.core.domain.fields import FieldType
from lekto.core.domain.identifiers import IdentifierSource
from lekto.core.domain.ids import TagId
from lekto.core.domain.master_data import Contact, TagScope
from lekto.core.domain.rights import TokenRight
from lekto.core.domain.tag_tree import TagTree
from lekto.core.domain.validation import MAX_NAME
from lekto.core.ports.repository import CountBy

PATH_SEPARATOR = " / "
type Scope = Literal["document", "contact", "document_type", "topic"]
"""`TagScope` as a parameter, without the enum's docstring in the schema."""


class IdentifierOut(BaseModel):
    kind: str
    value: str
    learned: bool | None  # training found it; else entered by hand
    topic: str | None
    person: bool | None  # a number that names a user (only they and admins see it)


class ContactOut(BaseModel):
    name: str
    aliases: list[str]
    groups: list[str]
    topics: list[str]
    documents: int
    identifiers: list[IdentifierOut] = []


class ContactsOut(BaseModel):
    contacts: list[ContactOut]


class DocumentTypeOut(BaseModel):
    name: str
    description: str | None
    groups: list[str]
    fields: list[str]
    relation_target: bool | None
    documents: int


class DocumentTypesOut(BaseModel):
    document_types: list[DocumentTypeOut]


class FieldOut(BaseModel):
    name: str
    type: str
    description: str | None
    choices: list[str]
    document_types: list[str] | None  # none: every type
    required: bool | None
    computed: str | None = None  # the template Lekto computes it from: nothing sets it


class FieldsOut(BaseModel):
    fields: list[FieldOut]


class TagsOut(BaseModel):
    """The tags of each scope asked for, each as its path from the top-level tag down."""

    document: list[str] | None = None
    closed: list[str] | None = None
    contact: list[str] | None = None
    document_type: list[str] | None = None
    topic: list[str] | None = None


def add_master_data_tools(tools: Tools, context: ApiContext) -> None:
    @tools.read(
        "contacts_list",
        "The contacts by name, with aliases, groups, topics and how many of your documents "
        "they have; query keeps those whose name or alias holds it. Master data are changed "
        "in the web UI.",
        needs=TokenRight.MASTER_DATA_READ,
    )
    async def contacts_list(
        ctx: Context, query: Annotated[str | None, Field(max_length=MAX_NAME)] = None
    ) -> str:
        user = principal_of(ctx).actor
        names = await Names.load(context, user)
        counts = await context.services.documents.document_counts(user, CountBy.CONTACT)
        wanted = None if query is None else query.casefold()
        return compact(
            ContactsOut(
                contacts=[
                    _contact(contact, names, counts.get(contact.id, 0))
                    for contact in await context.services.master_data.list_contacts(user)
                    if wanted is None
                    or any(wanted in name.casefold() for name in (contact.name, *contact.aliases))
                ]
            )
        )

    @tools.read(
        "contacts_get",
        "A contact by name with its identifiers you may see (IBAN, customer number, ...): "
        "entered by hand or learned by training, with their topic.",
        needs=TokenRight.MASTER_DATA_READ,
    )
    async def contacts_get(ctx: Context, name: str) -> str:
        user = principal_of(ctx).actor
        names = await Names.load(context, user)
        contact = await context.services.master_data.get_contact(user, names.find_contact(name))
        counts = await context.services.documents.document_counts(user, CountBy.CONTACT)
        out = _contact(contact, names, counts.get(contact.id, 0))
        out.identifiers = [
            IdentifierOut(
                kind=item.kind.value,
                value=item.value,
                learned=True if item.source is IdentifierSource.LEARNED else None,
                topic=names.topic(item.topic_id),
                person=True if item.user_id is not None else None,
            )
            for item in contact.identifiers
        ]
        return compact(out)

    @tools.read(
        "document_types_list",
        "The document types by name, with groups, the fields that apply to them, whether "
        "relations point to them (relation_target: contracts) and how many of your documents "
        "they have.",
        needs=TokenRight.MASTER_DATA_READ,
    )
    async def document_types_list(ctx: Context) -> str:
        user = principal_of(ctx).actor
        names = await Names.load(context, user)
        counts = await context.services.documents.document_counts(user, CountBy.DOCUMENT_TYPE)
        fields = list(names.fields.values())
        return compact(
            DocumentTypesOut(
                document_types=[
                    DocumentTypeOut(
                        name=item.name,
                        description=item.description,
                        groups=_paths(names, item.group_ids),
                        fields=[field.name for field in fields if field.applies_to(item.id)],
                        relation_target=item.relation_target or None,
                        documents=counts.get(item.id, 0),
                    )
                    for item in await context.services.master_data.list_document_types(user)
                ]
            )
        )

    @tools.read(
        "fields_list",
        f"The custom fields in their order with their type ({listed(FieldType)}), choices, the "
        "document types they apply to (none: every type); "
        "computed: the template Lekto computes the field from, which nothing else sets.",
        needs=TokenRight.MASTER_DATA_READ,
    )
    async def fields_list(ctx: Context) -> str:
        user = principal_of(ctx).actor
        names = await Names.load(context, user)
        return compact(
            FieldsOut(
                fields=[
                    FieldOut(
                        name=item.name,
                        type=item.data_type.value,
                        description=item.description,
                        choices=list(item.choices),
                        document_types=(
                            None
                            if item.document_type_ids is None
                            else sorted(
                                name
                                for id in item.document_type_ids
                                if (name := names.document_type(id)) is not None
                            )
                        ),
                        required=item.required or None,
                        computed=item.template,
                    )
                    for item in names.fields.values()
                ]
            )
        )

    @tools.read(
        "tags_list",
        "The tags by scope, in the order of their trees, each as its path from the top "
        f"'{PATH_SEPARATOR}' "
        "between names; the other tools take a tag's own name. document: tags of documents "
        "(a tag finds those below it too); closed: document tags of a season or a project "
        "that is over, still on their documents and found by them, but not to be set again; "
        "topic: topics (the topic of a document); contact and document_type: groups of "
        "contacts and types.",
        needs=TokenRight.MASTER_DATA_READ,
    )
    async def tags_list(
        ctx: Context, scope: Annotated[Scope | None, Field(description="Default: all.")] = None
    ) -> str:
        user = principal_of(ctx).actor
        tree = TagTree.of(await context.services.master_data.list_tags(user))
        scopes = list(TagScope) if scope is None else [TagScope(scope)]
        listed: dict[str, list[str]] = {}
        for wanted in scopes:
            for tag in tree.of_scope(wanted):
                key = "closed" if tag.id in tree.closed else wanted.value
                listed.setdefault(key, []).append(PATH_SEPARATOR.join(tree.path(tag.id)))
            listed.setdefault(wanted.value, [])
        return compact(TagsOut.model_validate(listed))


def _contact(contact: Contact, names: Names, documents: int) -> ContactOut:
    return ContactOut(
        name=contact.name,
        aliases=list(contact.aliases),
        groups=_paths(names, contact.group_ids),
        topics=sorted(name for id in contact.topic_ids if (name := names.topic(id)) is not None),
        documents=documents,
    )


def _paths(names: Names, ids: Iterable[TagId]) -> list[str]:
    """The names of groups `ids` (of contacts or types: `scope`)."""
    return sorted(name for id in ids if (name := names.groups.get(id)) is not None)
