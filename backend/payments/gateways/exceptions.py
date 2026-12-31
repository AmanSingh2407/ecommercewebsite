# Gateway Error
class GatewayError(Exception):
    """Only pass fixed internal codes. Never attach the provider response."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)
