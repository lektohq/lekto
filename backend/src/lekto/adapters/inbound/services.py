"""The services an instance of Lekto runs with, handed over by the composition root."""

from dataclasses import dataclass

from lekto.core.services.auth import AuthService
from lekto.core.services.automation import AutomationService
from lekto.core.services.bulk import BulkService
from lekto.core.services.classifier import ClassifierService
from lekto.core.services.configuration import ConfigurationService
from lekto.core.services.documents import DocumentService
from lekto.core.services.editing import EditingService
from lekto.core.services.expected import ExpectedService
from lekto.core.services.filling import FillingService
from lekto.core.services.folder_intake import FolderIntakeService
from lekto.core.services.folder_rules import FolderRuleService
from lekto.core.services.inbox import InboxService
from lekto.core.services.indexing import IndexingService
from lekto.core.services.intake_folders import IntakeFolderService
from lekto.core.services.jobs import JobsService
from lekto.core.services.lenses import LensService
from lekto.core.services.logos import LogoService
from lekto.core.services.mail_intake import MailIntakeService
from lekto.core.services.mail_rules import MailRuleService
from lekto.core.services.mail_sign_in import MailSignInService
from lekto.core.services.mailboxes import MailboxService
from lekto.core.services.maintenance import MaintenanceService
from lekto.core.services.master_data import MasterDataService
from lekto.core.services.oidc import OidcService
from lekto.core.services.open_identifiers import OpenIdentifierService
from lekto.core.services.pipeline import PipelineService
from lekto.core.services.presets import PresetService
from lekto.core.services.profiles import ProfileService
from lekto.core.services.proposals import ProposalService
from lekto.core.services.push import PushService
from lekto.core.services.relations import RelationService
from lekto.core.services.retention import RetentionService
from lekto.core.services.roles import RoleService
from lekto.core.services.rules import RuleService
from lekto.core.services.rules.dates import DateRules
from lekto.core.services.rules.retroactive import RuleApplicationService
from lekto.core.services.search import SearchService
from lekto.core.services.spaces import SpaceService
from lekto.core.services.stream import StreamService
from lekto.core.services.tasks.service import TaskService
from lekto.core.services.template_fields import TemplateFieldsService
from lekto.core.services.template_previews import TemplatePreviewService
from lekto.core.services.trash import TrashService
from lekto.core.services.updates import UpdateService
from lekto.core.services.users import UserService
from lekto.core.services.webhooks import WebhookDeliveryService, WebhookService


@dataclass(frozen=True)
class Services:
    """The use cases of Lekto, wired to the adapters (`composition.container.build_services`); the
    inbound adapters work with them."""

    auth: AuthService
    oidc: OidcService | None  # with a configured provider
    users: UserService
    roles: RoleService
    proposals: ProposalService
    profiles: ProfileService
    spaces: SpaceService
    master_data: MasterDataService
    open_identifiers: OpenIdentifierService
    logos: LogoService
    rules: RuleService
    rule_applications: RuleApplicationService
    dates: DateRules
    bulk: BulkService
    webhooks: WebhookService
    webhook_delivery: WebhookDeliveryService
    push: PushService
    tasks: TaskService
    lenses: LensService
    mailboxes: MailboxService
    mail_sign_in: MailSignInService
    mail_intake: MailIntakeService
    mail_rules: MailRuleService
    intake_folders: IntakeFolderService
    folder_intake: FolderIntakeService
    folder_rules: FolderRuleService
    relations: RelationService
    expected: ExpectedService
    stream: StreamService
    documents: DocumentService
    inbox: InboxService
    pipeline: PipelineService
    filling: FillingService
    template_fields: TemplateFieldsService
    template_previews: TemplatePreviewService
    retention: RetentionService
    editing: EditingService
    maintenance: MaintenanceService
    trash: TrashService
    updates: UpdateService
    presets: PresetService
    configuration: ConfigurationService
    jobs: JobsService
    automation: AutomationService
    indexing: IndexingService | None  # with a search index
    search: SearchService | None  # with a search index
    classifier: ClassifierService | None  # with a classifier
