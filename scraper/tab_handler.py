"""
Перехват новых вкладок при клике по офферу.

Часть офферов не открывает попап, а уводит на сайт партнёра (target=_blank или
window.open). Слушаем событие на уровне контекста, забираем URL и закрываем
вкладку, оставаясь на витрине.
"""

from playwright.async_api import BrowserContext, Page
from playwright.async_api import TimeoutError as PWTimeoutError


async def click_with_tab_guard(context: BrowserContext, page: Page, js: str, arg=None, timeout: int = 2500) -> str | None:
    """
    Выполняет клик и перехватывает новую вкладку, если она открылась.

    Клик обёрнут в context.expect_page с коротким таймаутом: если вкладка не
    появилась — значит это попап или навигация, возвращаем None. При появлении
    ждёт domcontentloaded, забирает URL и закрывает вкладку.
    """
    try:
        async with context.expect_page(timeout=timeout) as npi:
            if arg is None:
                await page.evaluate(js)
            else:
                await page.evaluate(js, arg)
        new_page = await npi.value
        try:
            await new_page.wait_for_load_state("domcontentloaded", timeout=8000)
        except Exception:
            pass
        url = new_page.url
        try:
            await new_page.close()
        except Exception:
            pass
        return url
    except PWTimeoutError:
        return None