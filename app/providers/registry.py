from app.providers.openai_compatible import OpenAICompatibleProvider


class LazyProvider:
    """Instantiate network SDK clients only when the first model call is made."""
    def __init__(self, config):
        self.config = config
        self._provider = None

    def complete(self, request):
        if self._provider is None:
            if self.config.type != "openai_compatible":
                raise ValueError(f"Unsupported provider type: {self.config.type}")
            self._provider = OpenAICompatibleProvider(
                base_url=self.config.base_url,
                api_key_env=self.config.api_key_env,
                timeout_seconds=self.config.timeout_seconds,
            )
        return self._provider.complete(request)


class ProviderRegistry:
    def __init__(self, provider_configs: dict):
        self.configs = provider_configs
        self._instances = {}

    def get(self, name: str):
        if name not in self.configs:
            raise KeyError(f"Provider '{name}' is not configured")
        if name not in self._instances:
            self._instances[name] = LazyProvider(self.configs[name])
        return self._instances[name]
