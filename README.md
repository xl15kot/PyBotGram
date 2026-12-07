# PyBotGram
Terminal Telegram bot client. In beta version
Attention, the program on Windows may differ in appearance from Linux
Recommended for use on Linux
```
██████╗ ██╗   ██╗██████╗  ██████╗ ████████╗ ██████╗ ██████╗  █████╗ ███╗   ███╗
██╔══██╗╚██╗ ██╔╝██╔══██╗██╔═══██╗╚══██╔══╝██╔════╝ ██╔══██╗██╔══██╗████╗ ████║
██████╔╝ ╚████╔╝ ██████╔╝██║   ██║   ██║   ██║  ███╗██████╔╝███████║██╔████╔██║
██╔═══╝   ╚██╔╝  ██╔══██╗██║   ██║   ██║   ██║   ██║██╔══██╗██╔══██║██║╚██╔╝██║
██║        ██║   ██████╔╝╚██████╔╝   ██║   ╚██████╔╝██║  ██║██║  ██║██║ ╚═╝ ██║
╚═╝        ╚═╝   ╚═════╝  ╚═════╝    ╚═╝    ╚═════╝ ╚═╝  ╚═╝╚═╝  ╚═╝╚═╝     ╚═╝
```
## Install
```bash
git clone https://github.com/xl15kot/PyBotGram.git
cd PyBotGram
pip install -r requirements.txt
python main.py
```
On first run, enter your bot token from [@BotFather](https://t.me/BotFather). Tokens can be saved for later use.
# Linux Screenshots:
<img width="1440" height="900" alt="image" src="https://github.com/user-attachments/assets/c721e2c9-e30f-4b32-be5f-d8ff6dd99b96" />
#Windows Screenshots:
<img width="961" height="483" alt="image" src="https://github.com/user-attachments/assets/ab29c87d-5760-43ce-918d-6ef4a40eaf77" />

---

## Русский
Терминальный Telegram-клиент для ботов. Бета-версия.

## Установка
```bash
git clone https://github.com/xl15kot/PyBotGram.git
cd PyBotGram
pip install python-telegram-bot colorama
python main.py
```
При первом запуске введите токен бота от [@BotFather](https://t.me/BotFather). Токены можно сохранить для повторного использования.

### Чат
- Получение и отправка сообщений в реальном времени
- Список чатов с превью последнего сообщения
- Локальное сохранение истории сообщений
- Отправка сообщений по username или ID (`:mes @user text`)

### Медиа
| Команда | Описание |
|---------|----------|
| `:s path` или `:s file_id` | Отправить стикер |
| `:p path [caption]` | Отправить фото |
| `:d path [caption]` | Отправить документ |
| `:v path [caption]` | Отправить видео |
| `:a path [caption]` | Отправить аудио |
| `:voice path` | Отправить голосовое сообщение |
| `:send path` | Отправить файл с автоопределением типа |

### Модерация (нужны права админа в группе)
| Команда | Описание |
|---------|----------|
| `:ban @user` | Забанить пользователя |
| `:unban @user` | Разбанить пользователя |
| `:kick @user` | Кикнуть пользователя |
| `:mute @user` | Замутить пользователя |
| `:unmute @user` | Размутить пользователя |

### Чёрный список
| Команда | Описание |
|---------|----------|
| `:block @user` | Добавить в чёрный список |
| `:unblock @user` | Убрать из чёрного списка |
| `:blocklist` | Показать чёрный список |

### Сообщения
| Команда | Описание |
|---------|----------|
| `:r text` | Ответить на последнее сообщение |
| `:fwd @user` | Переслать последнее сообщение |
| `:del` | Удалить последнее отправленное сообщение |
| `:find text` | Поиск в истории чата |

### Другое
| Команда | Описание |
|---------|----------|
| `:info` | Показать информацию о текущем чате |
| `:clear` | Очистить локальную историю чата |
| `:emoji` | Вкл/выкл эмодзи |
| `:update` | Проверить и применить обновления |
| `:set` | Меню настроек |
| `:h` | Помощь |
| `:q` | Выход |

## Зависимости
- `python-telegram-bot>=20.0`
- `colorama`

