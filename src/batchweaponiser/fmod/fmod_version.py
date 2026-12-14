"""Shared validation of native Studio version text, tuple and build evidence."""
import re


def studio_version_evidence(info):
    """Match structured identity with short labels or the observed Studio banner.

    The adapter retains studio.version.text verbatim. In real Studio this is a
    display banner, not a bare semantic version. Do not silently normalize it in
    the project/token identity or infer a build from an unrecognized suffix.
    """
    text = info.tool_version
    version = info.version_tuple
    if (type(version) not in (tuple, list) or len(version) != 3
            or any(type(n) is not int or n < 0 for n in version)):
        raise ValueError('Studio structured version is malformed')
    if type(text) is not str or len(text) > 512:
        raise ValueError('Studio version text is missing or unbounded')
    short = re.fullmatch(r'(\d{1,4})\.(\d{1,4})\.(\d{1,4})', text)
    banner = re.fullmatch(r'Version (\d{1,4})\.(\d{1,4})\.(\d{1,4}), (?:32|64)-bit, '
                         r'Qt \d{1,4}\.\d{1,4}\.\d{1,4} under LGPL, Build #(\d{1,10})', text)
    matched = short or banner
    if not matched or tuple(int(matched[i]) for i in (1, 2, 3)) != tuple(version):
        raise ValueError('Studio version text and parsed identity disagree')
    build = (info.details or {}).get('build_number')
    if build is not None and (type(build) is not int or build < 0):
        raise ValueError('Studio build identity is malformed')
    if banner and (type(build) is not int or int(banner[4]) != build):
        raise ValueError('Studio banner and structured build identity disagree')
    return {'display_text': text, 'build_number': build}
