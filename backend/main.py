from app.core.config import Settings
from app.interfaces.http.app import create_app

app = create_app(Settings.load())
