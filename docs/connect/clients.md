# Clients

## pylekto

[pylekto](https://github.com/lektohq/pylekto) is the Python client of the REST API, async, on
PyPI (`pip install pylekto`). It reaches every operation an API token may use, follows the event
stream and receives what Lekto sends to a webhook. It speaks every version of the API from 0.16
on: it reads which one the Lekto it reaches speaks, and refuses a request that Lekto does not
take yet before it is sent. The migration client and the Home Assistant integration use it.

```python
import asyncio

from pylekto import LektoClient


async def main() -> None:
    async with LektoClient("https://lekto.example.com", "lekto_…") as lekto:
        async for document in lekto.documents.list(lane=["red"]):
            print(document.title)


asyncio.run(main())
```

## Home Assistant

[Lekto for Home Assistant](https://github.com/lektohq/lekto-homeassistant) brings Lekto into Home
Assistant: sensors for the inbox and the documents, an event for automations when a document comes
in, is filed or needs a look, actions to upload a file and fetch the mailboxes, and an update
entity for new releases of Lekto. It talks to Lekto in the local network with an API token. Its
README tells how to install it and which rights its token needs.
