"""The one error the plugin build raises."""


class PluginError(ValueError):
    """plugin/ can't be built. Holds every problem found, each one a plain sentence."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems
