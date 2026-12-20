"""
Реэкспорт ORM-моделей.

Импорт этого пакета регистрирует все таблицы в Base.metadata — именно поэтому
init_db() делает `import backend.models` перед create_all.
"""

from backend.models.competitor import Competitor
from backend.models.match_cache import MatchCache
from backend.models.offer import Offer
from backend.models.scrape_run import ScrapeRun

__all__ = ['Competitor', 'Offer', 'ScrapeRun', 'MatchCache']