from evalforge.adapters.base import AdapterResponse, AppInput


class MockAdapter:
    """Offline stand-in for an app. The same case always gets the same answer."""

    def invoke(self, case: AppInput, timeout_s: float) -> AdapterResponse:
        words = len(case.input.split())
        return AdapterResponse(
            output=f"Mock answer to: {case.input}",
            input_tokens=words,
            output_tokens=words + 3,
            model="mock",
            latency_ms=100.0 + words,
            simulated=True,
        )
