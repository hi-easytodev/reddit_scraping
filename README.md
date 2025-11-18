Отлично, вот исчерпывающая инструкция по сбору данных с Reddit для вашей базы. Этот документ послужит вам пошаговым руководством для всех будущих сессий парсинга.



---


## **Инструкция по парсингу данных с Reddit для RAG-базы**

Этот документ описывает полный процесс сбора текстовых данных (посты и комментарии) из социальной сети Reddit для последующего использования в RAG-системе (Retrieval-Augmented Generation).

**Последнее обновление документа:** 2 ноября 2025 г.

### **Раздел 1: Текущий статус сбора данных**

На сегодняшний день была проведена одна масштабная сессия сбора данных, которая заложила основу для RAG-базы.

* Дата сбора: 26 октября 2025 г.
* Формат ID сессии (batch_id): Данные этой сессии помечены в базе данных ID в формате reddit_[имя сабреддита]_2025-10-26, что позволяет точно отслеживать источники и даты сбора.
* Собранные сабреддиты:

1. tax
2. taxpros
3. smallbusiness
4. Entrepreneur
5. freelance
6. personalfinance

* Общее количество собранных постов: ~2800-3000 (точное количество можно посмотреть в вашей базе Supabase).
* Критерий сбора: Посты с 1 или более комментарием, отсортированные по релевантности за последний год на момент сбора.


### **Раздел 2: Подготовка к работе (выполняется один раз)**

Перед первым запуском необходимо настроить рабочее окружение.

**Шаг 1: Установка Python**

Убедитесь, что на вашем компьютере установлен Python. Скачать его можно с официального сайта [python.org](https://python.org).

**Шаг 2: Установка необходимых библиотек**

Откройте терминал (командную строку) и выполните следующую команду для установки всех нужных библиотек:

```bash

pip install praw supabase python-dotenv

```


**Шаг 3: Получение API-ключей Reddit**

1.  Зайдите в Reddit под своим аккаунтом.
2.  Перейдите на страницу [**preferences/apps**](https://www.reddit.com/prefs/apps).
3.  Нажмите **"are you a developer? create an app..."**.
4.  Заполните форму:

&nbsp;   *   **name:** `Supabase Tax Collector` (или любое другое имя)
&nbsp;   *   Выберите **`script`**
&nbsp;   *   **redirect uri:** `http://localhost:8080`
5.  Нажмите **"create app"**.
6.  Скопируйте два ключа:

&nbsp;   *   **personal use script** — это ваш `REDDIT_CLIENT_ID`.
&nbsp;   *   **secret** — это ваш `REDDIT_CLIENT_SECRET`.


**Шаг 4: Получение ключей Supabase**

1.  Зайдите в ваш проект Supabase.
2.  Перейдите в **Settings** (иконка шестеренки) -> **API**.
3.  Скопируйте:

&nbsp;   *   **Project URL** — это ваш `SUPABASE_URL`.
&nbsp;   *   Ключ `anon` `public` — это ваш `SUPABASE_KEY`.


### **Раздел 3: Скрипт для парсинга**

Это финальная, оптимизированная версия скрипта. Он принимает имя сабреддита как аргумент, что позволяет запускать сбор данных порционно и надежно.

**Шаг 1: Создайте файл `reddit_scraper.py`**

Создайте на вашем компьютере текстовый файл и назовите его `reddit_scraper.py`.

**Шаг 2: Скопируйте в него следующий код**


```python
import os

import praw

import datetime

import sys

from supabase import create_client, Client



# --- НАСТРОЙКИ: ЗАПОЛНИТЕ ЭТИ ПОЛЯ ---
SUPABASE_URL = "YOUR_SUPABASE_URL"
SUPABASE_KEY = "YOUR_SUPABASE_ANON_KEY"
REDDIT_CLIENT_ID = "YOUR_REDDIT_CLIENT_ID"
REDDIT_CLIENT_SECRET = "YOUR_REDDIT_CLIENT_SECRET"
REDDIT_USER_AGENT = "SupabaseTaxCollector/0.3 by YourUsername" # Замените YourUsername на ваш ник



# --- ОБЩИЕ ПАРАМЕТРЫ СБОРА ДАННЫХ ---
SEARCH_KEYWORDS = [
&nbsp;   'self employment tax', '1099-NEC', 'Schedule C', 'quarterly estimated tax', 'sole proprietor',
&nbsp;   'freelancer tax', 'independent contractor tax', 'gig worker tax', 'estimated payments', '1099-K',
&nbsp;   'LLC vs S-Corp', 'single member LLC', 'S-Corp election', 'reasonable salary S-Corp',
&nbsp;   'partnership tax', 'Form 1065', 'Schedule K-1', 'electing S-Corp',
&nbsp;   'business expenses', 'home office deduction', 'qualified business income', 'QBI deduction', 
&nbsp;   'vehicle expenses', 'mileage deduction', 'depreciation', 'Section 179', 'startup costs',
&nbsp;   'health insurance deduction', 'SEP IRA', 'Solo 401k', 'SIMPLE IRA',
&nbsp;   'IRS notice CP2000', 'audit help', 'underpayment penalty', 'back taxes', 'tax debt', 
&nbsp;   'penalty abatement', 'offer in compromise', 'payroll tax', 'W-2 vs 1099',
&nbsp;   'hiring employee', 'contractor vs employee'
]
POST_LIMIT_PER_KEYWORD = 40 
EXPERT_FLAIRS = ['cpa', 'tax pro', 'ea', 'enrolled agent', 'tax attorney', 'tax professional']
# --- КОНЕЦ НАСТРОЕК ---


def initialize_clients():
&nbsp;   supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)
&nbsp;   reddit = praw.Reddit(
&nbsp;       client_id=REDDIT_CLIENT_ID,
&nbsp;       client_secret=REDDIT_CLIENT_SECRET,
&nbsp;       user_agent=REDDIT_USER_AGENT,
&nbsp;   )
&nbsp;   return supabase, reddit

def format_data_for_supabase(post, comments_data, has_expert_advice_flag, subreddit_name):
&nbsp;   discussion_data = {
&nbsp;       "post_url": f"https://www.reddit.com{post.permalink}",
&nbsp;       "post_title": post.title,
&nbsp;       "post_body": post.selftext,
&nbsp;       "post_author": post.author.name if post.author else "[deleted]",
&nbsp;       "comments": comments_data
&nbsp;   }
&nbsp;   record = {
&nbsp;       "post_id": post.id,
&nbsp;       "source_identifier": subreddit_name,
&nbsp;       "discussion_data": discussion_data,
&nbsp;       "has_expert_advice": has_expert_advice_flag,
&nbsp;       "post_author_name": post.author.name if post.author else "[deleted]",
&nbsp;       "post_created_date": datetime.datetime.fromtimestamp(post.created_utc, tz=datetime.timezone.utc).isoformat(),
&nbsp;       "comments_count": post.num_comments,
&nbsp;       "post_upvotes": post.score,
&nbsp;       "batch_id": f"reddit_{subreddit_name}_{datetime.date.today().isoformat()}"
&nbsp;   }
&nbsp;   return record

def main(subreddit_to_scrape, time_filter='year'):
&nbsp;   """Основная функция, принимающая имя сабреддита и временной фильтр."""
&nbsp;   supabase, reddit = initialize_clients()
&nbsp;   print(f"Подключение к Reddit и Supabase установлено.")
&nbsp;   
&nbsp;   all_records = []
&nbsp;   processed_post_ids = set()


&nbsp;   subreddit = reddit.subreddit(subreddit_to_scrape)
&nbsp;   print(f"\n--- Начинаем работу с сабреддитом: r/{subreddit_to_scrape} (фильтр: {time_filter}) ---")
&nbsp;   
&nbsp;   for keyword in SEARCH_KEYWORDS:
&nbsp;       print(f"  Ищем посты по ключевому слову: '{keyword}'...")
&nbsp;       try:
&nbsp;           search_results = subreddit.search(keyword, sort='relevance', time_filter=time_filter, limit=POST_LIMIT_PER_KEYWORD)
&nbsp;           
&nbsp;           for post in search_results:
&nbsp;               if post.num_comments == 0:
&nbsp;                   continue
&nbsp;               if post.id in processed_post_ids:
&nbsp;                   continue
&nbsp;               
&nbsp;               post.comments.replace_more(limit=0)
&nbsp;               comments_data = []
&nbsp;               has_expert_advice_flag = False
&nbsp;               for comment in post.comments.list():
&nbsp;                   author_flair = str(comment.author_flair_text).lower() if comment.author_flair_text else ""
&nbsp;                   if any(flair in author_flair for flair in EXPERT_FLAIRS):
&nbsp;                       has_expert_advice_flag = True
&nbsp;                   comments_data.append({
&nbsp;                       "body": comment.body, "author": comment.author.name if comment.author else "[deleted]",
&nbsp;                       "upvotes": comment.score, "author_flair": author_flair
&nbsp;                   })
&nbsp;               record = format_data_for_supabase(post, comments_data, has_expert_advice_flag, subreddit_to_scrape)
&nbsp;               all_records.append(record)
&nbsp;               processed_post_ids.add(post.id)
&nbsp;       except Exception as e:
&nbsp;           print(f"    Ошибка при поиске по слову '{keyword}': {e}")


&nbsp;   if not all_records:
&nbsp;       print("\nНе найдено новых постов для добавления.")
&nbsp;       return


&nbsp;   print(f"\nСобрано {len(all_records)} уникальных постов. Загружаем в Supabase...")
&nbsp;   
&nbsp;   try:
&nbsp;       data, count = supabase.table('reddit_discussions').upsert(all_records, on_conflict='post_id').execute()
&nbsp;       print(f"Успешно обработано {len(data[1])} записей.")
&nbsp;   except Exception as e:
&nbsp;       print(f"Ошибка при загрузке данных в Supabase: {e}")


if __name__ == "__main":
&nbsp;   if len(sys.argv) < 2:
&nbsp;       print("Ошибка: Укажите имя сабреддита.")
&nbsp;       print("Пример 1 (сбор за год): python reddit_scraper.py tax")
&nbsp;       print("Пример 2 (сбор за неделю): python reddit_scraper.py tax week")
&nbsp;       sys.exit(1)
&nbsp;   
&nbsp;   target_subreddit = sys.argv[1]
&nbsp;   time_period = 'year'
&nbsp;   if len(sys.argv) > 2:
&nbsp;       time_period = sys.argv[2]
&nbsp;       if time_period not in ['all', 'year', 'month', 'week', 'day']:
&nbsp;           print(f"Ошибка: Неверный временной фильтр '{time_period}'. Используйте 'year', 'month' или 'week'.")
&nbsp;           sys.exit(1)
&nbsp;           
&nbsp;   main(target_subreddit, time_period)

```


**Шаг 3: Вставьте ваши ключи**

Откройте файл `reddit_scraper.py` и в самом верху, в блоке "НАСТРОЙКИ", вставьте ваши реальные ключи вместо `YOUR_...`.

### **Раздел 4: Процесс сбора данных**

**Шаг 1: Первичный сбор данных (для нового сабреддита)**

Откройте терминал в папке, где лежит ваш скрипт, и выполните команду, указав имя сабреддита. Например, для сбора данных из `r/Accounting`:

```bash

python reddit_scraper.py Accounting

```

По умолчанию скрипт будет искать посты за последний год (`year`).


**Шаг 2: Регулярное обновление базы (например, еженедельно)**

Чтобы собрать только свежие посты, не сканируя всё заново, добавьте второй аргумент: `week` или `month`.

```bash

# Собрать посты за последнюю неделю из r/tax
python reddit_scraper.py tax week


# Собрать посты за последний месяц из r/smallbusiness
python reddit_scraper.py smallbusiness month

```

Выполняйте эти команды по очереди для каждого сабреддита из вашего списка, чтобы поддерживать базу в актуальном состоянии.

### **Раздел 5: Распространенные ошибки и как их избежать**

1.  **`IndentationError` (Ошибка отступов):**
&nbsp;   *   **Проблема:** Python очень чувствителен к пробелам в начале строки. Эта ошибка возникает, если вы случайно нарушили структуру отступов при редактировании кода.
&nbsp;   *   **Решение:** Никогда не смешивайте табы и пробелы. Используйте встроенные в редактор кода инструменты для форматирования или просто скопируйте рабочий код из этой инструкции заново.

2.  **`[Errno 2] No such file or directory` (Файл не найден):**
&nbsp;   *   **Проблема:** Вы пытаетесь запустить скрипт из папки, в которой его нет.
&nbsp;   *   **Решение:** Перед запуском команды `python reddit_scraper.py ...` убедитесь, что вы находитесь в нужной папке. Используйте команду `cd <путь_к_папке>` для навигации в терминале.

3.  **`statement timeout` (Таймаут загрузки в Supabase):**
&nbsp;   *   **Проблема:** Вы пытаетесь загрузить слишком много данных за один раз.
&nbsp;   *   **Решение:** Эта инструкция решает проблему, запуская сбор для каждого сабреддита отдельно. Если даже в этом случае данных будет слишком много (например, вы увеличите `POST_LIMIT_PER_KEYWORD` до 100), вам понадобится реализовать пакетную загрузку (batching), как мы обсуждали ранее.

4.  **Ошибки, связанные с API-ключами:**
&nbsp;   *   **Проблема:** Неправильно скопированы или перепутаны местами ключи Reddit или Supabase.
&nbsp;   *   **Решение:** Внимательно перепроверьте все ключи в начале скрипта. Убедитесь, что `CLIENT_ID` на месте `CLIENT_ID`, `SECRET` на месте `SECRET` и т.д.

Следуя этой инструкции, вы сможете систематически и эффективно пополнять вашу базу данных качественными обсуждениями с Reddit.