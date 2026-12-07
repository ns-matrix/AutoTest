async def region(page, selector):
    loc=page.locator(selector).first
    # Capture the nearest meaningful container rather than a tiny control.
    return loc.locator('xpath=ancestor-or-self::*[self::section or self::article or self::form or self::table or @role="tabpanel" or @role="group" or contains(concat(" ",normalize-space(@class)," ")," card ")][1]') if await loc.locator('xpath=ancestor-or-self::*[self::section or self::article or self::form or self::table or @role="tabpanel" or @role="group" or contains(concat(" ",normalize-space(@class)," ")," card ")][1]').count() else loc
async def capture(page,selector,path,exact=False):
    loc=page.locator(selector).first if exact else await region(page,selector)
    await loc.screenshot(path=str(path),type='jpeg',timeout=4000)
    return (await loc.inner_text(timeout=2000))[:12000]
