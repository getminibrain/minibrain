from http.cookiejar import CookieJar, DefaultCookiePolicy


def no_cookies() -> CookieJar:
    return CookieJar(policy=DefaultCookiePolicy(allowed_domains=[]))
