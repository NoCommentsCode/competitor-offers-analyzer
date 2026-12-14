"""Клик с перехватом новой вкладки: если оффер ведёт на партнёра — забираем URL и закрываем вкладку."""
from playwright.async_api import BrowserContext, Page
from playwright.async_api import TimeoutError as PWTimeoutError


async def click_with_tab_guard(context: BrowserContext, page: Page, js: str, arg=None, timeout: int = 2500) -> str | None:
    """Выполняет клик (js). Если открылась новая вкладка — возвращает её URL и закрывает; иначе None."""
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