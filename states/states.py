from aiogram.fsm.state import StatesGroup, State


class CheckoutStates(StatesGroup):
    full_name = State()
    phone = State()
    city = State()
    address = State()
    payment_method = State()
    confirm = State()


