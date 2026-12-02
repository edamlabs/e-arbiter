"""infra/errors: every exception e-arbiter raises, one section per entity — what the app may raise is read here."""


##### CORE #####
class CoreError(Exception):
    """The root of every e-arbiter error."""


##### PROVIDERS #####
class ProviderError(CoreError):
    """A provider failed at its border: the foreign error is its cause."""


class GpuError(ProviderError):
    """The GPU management library refused or failed a query."""


class ContainerError(ProviderError):
    """The container runtime refused or failed a request."""


class ServeError(ProviderError):
    """A model server refused or failed a sleep, a wake or a probe."""


class KvError(ProviderError):
    """An elastic KV pool could not be read or capped."""


class IntentError(ProviderError):
    """The intent store's directory could not be read or written."""


class SnapshotError(ProviderError):
    """The snapshot could not be published."""


class SessionError(ProviderError):
    """The session keeper could not be read."""


##### LOGIC #####
class LabelError(CoreError):
    """A container declares arbiter labels that do not form a tenant."""


class LeadError(CoreError):
    """A second daemon was started where one already leads: one writer per host."""
