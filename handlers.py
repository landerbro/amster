from aiogram import types
from aiogram.dispatcher import FSMContext
from aiogram.dispatcher.filters import Command
from aiogram.dispatcher.filters.state import StatesGroup, State
from aiogram.types import Message
import datetime
from aiogram.types import InputFile
from loader import dp
from config import admin_id
from loader import storage, bot

class Test(StatesGroup):
    Q1 = State()
    Q2 = State()
    Q3 = State()

async def send_to_admin(dp):
    await bot.send_message(chat_id=admin_id, text='Бот запущен')

@dp.message_handler(commands=['start'])
async def opros(msg: Message):
    await msg.answer("Доброго времени суток. Уделите, пожалуйста, пару минут своего времени на наш маленький опрос.\nв подарок вы получите беслпатный кофе;)\nдля начала отправьте ваше имя")
    await Test.Q1.set()
@dp.message_handler(state=Test.Q1)
async def opros(msg:Message,state:FSMContext):
    name=msg.text
    await state.update_data(name=name)
    await msg.answer("оставьте небольшой отзыв")
    await Test.Q2.set()
@dp.message_handler(state=Test.Q2)
async def opros2(msg:Message,state:FSMContext):
    data = await state.get_data()
    name = data.get("name")
    otzyv = msg.text
    f = open('com.txt', 'a')
    time = datetime.datetime.now()
    time.strftime("%A, %d. %B %Y %I:%M%p")
    f.write('Время: '+str(time)+'\n' + 'имя гостя: ' + name + '\n' + 'отзыв: ' + otzyv + '\n\n')
    f.close()
    await bot.send_message(chat_id=admin_id, text='имя гостя: ' + name + '\n' + 'отзыв: ' + otzyv)
    await state.finish()
    ph = open('thx.jpg', 'rb')
    await bot.send_photo(msg.from_user.id, ph,caption='Благодарим за ваш отзыв!')
    await state.finish()
@dp.message_handler(text='коменты')
async def end(msg:Message):
    f=open('com.txt','r')
    a=f.read()
    await bot.send_message(chat_id=admin_id, text=a)
