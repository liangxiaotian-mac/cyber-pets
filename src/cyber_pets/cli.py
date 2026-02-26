from __future__ import annotations

from datetime import datetime

from .models import PetContext
from .pet import CyberPet


def main() -> None:
    pet = CyberPet()
    print("Cyber Pets MVP 已启动，输入 q 退出。")
    while True:
        text = input("你: ").strip()
        if text.lower() in {"q", "quit", "exit"}:
            break
        now = datetime.now()
        context = PetContext(
            weather="clear",
            hour=now.hour,
            interaction_score=1.0,
            ignored_hours=0.0,
        )
        print("宠物:", pet.interact(text, context))


if __name__ == "__main__":
    main()
