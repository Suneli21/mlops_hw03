import asyncio
import json
from pathlib import Path
from nimbusdesk.infrastructure.database import SessionFactory
from nimbusdesk.infrastructure.models import Organization, User


async def main():
    state_path = Path("data/service_state.json")

    with state_path.open("r", encoding="utf-8") as file:
        state = json.load(file)

    async with SessionFactory() as session:
        for account in state["accounts"]:
            organization = await session.get(Organization, account["tenant_id"])

            if organization is None:
                organization = Organization(id=account["tenant_id"], name=account["name"], plan=account["plan"])
                session.add(organization)

        await session.flush()

        for identity in state["identities"]:
            user = await session.get(User, identity["user_id"])

            if user is None:
                session.add(User(id=identity["user_id"], organization_id=identity["tenant_id"], role=identity["role"]))

        await session.commit()

    print("Database seeded successfully")


if __name__ == "__main__":
    asyncio.run(main())