"""`/documents/{id}/origin`: where a document came from."""

from uuid import UUID

from fastapi import APIRouter

from lekto.adapters.inbound.rest.auth import PROTECTED, CurrentUser, area
from lekto.adapters.inbound.rest.context import Context
from lekto.adapters.inbound.rest.problems import problem_responses
from lekto.adapters.inbound.rest.schemas.origins import FolderOriginOut, MailOriginOut, OriginOut
from lekto.core.domain.ids import DocumentId
from lekto.core.domain.rights import TokenRight

DOCUMENTS_AREA = area(TokenRight.DOCUMENTS_READ, TokenRight.DOCUMENTS_WRITE)
router = APIRouter(
    route_class=DOCUMENTS_AREA, prefix="/documents", tags=["documents"], dependencies=PROTECTED
)


@router.get(
    "/{id}/origin",
    summary="Where a document came from",
    description=(
        "Needs read access. For a document a mail brought (`mail`): the mailbox, the rule, "
        "sender, recipients, subject, its dates and who forwarded it. For one an intake folder "
        "brought (`folder`): the folder, the rule and the file's path. Null for any other."
    ),
    response_model=OriginOut,
    responses=problem_responses(401, 404, 422),
)
async def origin(id: UUID, user: CurrentUser, context: Context) -> OriginOut:
    mail = await context.services.mail_intake.origin(user, DocumentId(id))
    folder = await context.services.folder_intake.origin(user, DocumentId(id))
    return OriginOut(
        mail=None if mail is None else MailOriginOut.of(mail),
        folder=None if folder is None else FolderOriginOut.of(folder),
    )
