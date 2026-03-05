from aiogram import Bot
from aiogram.types import BotCommand, BotCommandScopeDefault


async def set_main_menu(bot: Bot) -> None:
    commands = [
        BotCommand(command="start", description="Запустить бота"),
        BotCommand(command="catalog", description="Открыть каталог"),
        BotCommand(command="cart", description="Корзина"),
        BotCommand(command="help", description="Помощь"),
    ]

    await bot.set_my_commands(commands, scope=BotCommandScopeDefault())


