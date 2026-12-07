from pydantic import TypeAdapter
import requests
from tg_analyzer.dto import ChannelAnalyticsDTO, ChannelNotFoundError 

_ANALYTICS_ADAPTER = TypeAdapter(ChannelAnalyticsDTO)

class ApiBackendClient:
    def __init__(self, base_url: str, timeout: float = 60.0):
        self.base_url = base_url.rstrip('/')
        self.timeout = timeout
        self.session = requests.Session()

    def channel_url(self, endpoint: str) -> str:
        return f"{self.base_url}/api/v1/channels/{endpoint}"

    @staticmethod
    def _handle_errors(response: requests.Response):
        if response.ok: return
        try:
            data = response.json()
            detail = data.get("detail", response.text) if isinstance(data, dict) else response.text
        except ValueError:
            data = None
            detail = response.text
        if response.status_code == 404 and (err:=ChannelNotFoundError.from_dict(data)):
            raise err
        if response.status_code == 422:
            raise ValueError(detail)
        response.raise_for_status()

    def sync_channel(self, username: str | int):
        params = {"username": username}
        response = self.session.post(self.channel_url("sync"), params=params, timeout=self.timeout)
        self._handle_errors(response)
        return response.json()

    def get_analytics(self, username: str | int, tz: str):
        params = {"username": username, "tz": tz}
        response = self.session.get(self.channel_url("analytics"), params=params, timeout=self.timeout)
        self._handle_errors(response)
        return _ANALYTICS_ADAPTER.validate_json(response.text)