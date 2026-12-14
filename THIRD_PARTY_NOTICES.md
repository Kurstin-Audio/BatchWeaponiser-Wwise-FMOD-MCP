# Third-party notices

BatchWeaponiser MCP connects to separately installed FMOD Studio and
Audiokinetic Wwise authoring applications. The release contains the project's
MCP runtime, widget and FMOD Studio Bridge. No vendor application, middleware
binary, SDK headers, authoring project or example media ships in the package.

## Python dependencies

These dependencies install separately. The versions below identify the
reviewed environment. Each dependency keeps its upstream license and notices.

| Package | Reviewed version | Upstream license |
| --- | --- | --- |
| anyio | 4.15.1 | [MIT](https://github.com/agronholm/anyio/blob/master/LICENSE) |
| mcp | 2.1.1 | [MIT](https://github.com/modelcontextprotocol/python-sdk/blob/main/LICENSE) |
| waapi-client | 0.8.1 | [Apache-2.0](https://github.com/audiokinetic/waapi-client-python/blob/master/LICENSE) |

The runtime also imports libraries supplied by the MCP dependency graph,
including mcp-types (MIT), Pydantic (MIT) and Starlette (BSD-3-Clause).
Installed dependency distributions contain their applicable license files or
metadata.

## Authoring interfaces

The FMOD Studio Bridge uses the Studio scripting interface. Source references
include API identifiers, object and field names, factual ranges, and small
documented call and CSV examples used to explain or recognize input. The
FMOD Studio Software EULA section 1.4 addresses sample source snippets from
the scripting documentation and distinguishes example media. FMOD material
remains subject to the applicable FMOD terms. See the [FMOD Studio scripting
reference](https://www.fmod.com/docs/2.03/studio/scripting-terminal-reference.html)
and [FMOD legal terms](https://www.fmod.com/legal).

The Wwise adapter calls WAAPI using Audiokinetic's Python client and published
procedure and query syntax. The Audiokinetic SDK and Wwise runtime are
separate products with their own terms. See the [WAAPI client
repository](https://github.com/audiokinetic/waapi-client-python) and
[Audiokinetic SDK agreement](https://www.audiokinetic.com/download/documents/License_Agreements/Audiokinetic_SDK_Agreement_v3_2024-07-30.pdf).

FMOD and Wwise are identified for interoperability. This project is
independent of Firelight Technologies and Audiokinetic.
