# Первый перевод с русского на английский

В [pairs.tsv](pairs.tsv) 48 предложений, по 12 на научную речь, биологические наблюдения, сказочную прозу и разговорные реплики. Пары составлены с помощью языковой модели до запуска переводчиков. Для каждого предложения задан один английский вариант без независимой экспертной проверки. Выборка служит для разбора ошибок. Она слишком мала для выводов о превосходстве модели на целых документах или качестве редактирования.

## Результаты

| Модель | BLEU ↑ | TER ↓ | METEOR ↑ | hLEPOR ↑ | COMET ↑ | Медиана, мс ↓ |
|---|---:|---:|---:|---:|---:|---:|
| OPUS-MT ru-en | 38,26 | 52,74 | 0,64337 | 0,717 | 0,8245 | 67,4 |
| HY-MT1.5 1.8B | 33,88 | 57,99 | 0,67967 | 0,746 | 0,8605 | 182,4 |
| HY-MT1.5 7B | 43,49 | 46,58 | 0,73294 | 0,788 | 0,8863 | 627,5 |
| TranslateGemma 4B | 36,03 | 51,83 | 0,71588 | 0,769 | 0,8650 | 423,6 |
| TranslateGemma 12B | 40,88 | 49,54 | 0,73116 | 0,785 | 0,8762 | 1245,1 |
| TranslateGemma 27B | 45,25 | 44,29 | 0,73288 | 0,793 | 0,8847 | 2690,5 |

[Переводы и время](results/run/) · [Оценки COMET по предложениям](results/semantic/) · [Все метрики по группам и в целом](results/scores.json)

Каждая конфигурация получила одинаковые 48 исходных предложений в порядке TSV, по одному, без эталона, стилевых указаний, контекста и принятых правок. Порядок сохранён в JSON. Время в поле `seconds` измерено после одного прогрева, от вызова переводчика до готовой строки. Для GGUF оно включает локальный HTTP-запрос. Исходные ответы после удаления внешних пробелов сохранены без редактирования, включая ошибки и грубые выражения.

## Воспроизведение

Выполняйте команды из корня репозитория в терминале macOS или Linux. Для расчётов использовались Python 3.12.4, Apple M3 Pro и 36 ГиБ объединённой памяти. Для повторного расчёта по готовым ответам начните с раздела о метриках.

### Получение переводов

Подготовьте Python-окружение по [инструкции редактора](../README.md). Для опыта достаточно зависимостей из `requirements.txt`. Сценарий `fetch.py` загружает только указанные модели и проверяет SHA-256. Имена, размеры и ревизии GGUF зафиксированы в [manifest.json](manifest.json), файлы OPUS-MT — в [fetch_models.py](../fetch_models.py). Условия использования определены поставщиками [OPUS-MT](https://huggingface.co/Helsinki-NLP/opus-mt-ru-en), [HY-MT](https://github.com/Tencent-Hunyuan/Hy-MT) и [TranslateGemma](https://huggingface.co/google/translategemma-4b-it).

Для всех переводчиков потребуется около 32,4 ГБ на диске. Можно выполнить опыт с одной моделью, оставив только её код в обеих командах.

```sh
.venv/bin/python experiments/fetch.py opus hy18 hy7 tg4 tg12 tg27
for model in opus hy18 hy7 tg4 tg12 tg27
do
    .venv/bin/python experiments/translate.py "$model" || break
done
```

- `opus` использует [движок редактора](../engine.py), CTranslate2 на CPU в режиме int8_float32, четыре потока, ширину луча 4 и пустой префикс.
- `hy18` и `hy7` соответствуют HY-MT1.5 1.8B и 7B в GGUF Q4_K_M от Tencent. Шаблоны в [translate.py](translate.py) учитывают разные служебные токены двух версий.
- `tg4`, `tg12`, `tg27` соответствуют TranslateGemma 4B, 12B и 27B в GGUF Q4_K_M от mradermacher. Языки заданы в шаблоне TranslateGemma.

Для GGUF нужен [llama-server b7200](https://github.com/ggml-org/llama.cpp/releases/tag/b7200) в PATH или по пути в переменной `LLAMA_SERVER`. Скрипт запускает сервер на 127.0.0.1:18479, использует четыре потока, контекст 1024, температуру 0, seed 42 и лимит 128 выходных токенов. В исходном опыте применялось ускорение Metal. Задержка зависит от устройства и способа вызова.

### Расчёт метрик

Для проверки опубликованных результатов скопируйте данные в рабочую папку. После собственного прогона пропустите эти команды. Используйте пустой каталог `experiments/local` для каждой новой серии.

```sh
mkdir -p experiments/local
cp -R experiments/results/run experiments/local/
cp -R experiments/results/semantic experiments/local/
```

Для новых переводов или независимого пересчёта COMET выполните команды ниже. При использовании готовых оценок этот этап можно пропустить. WMT22-COMET-DA получает исходник, перевод и эталон. Параметры энкодера загружаются из контрольной точки COMET, для XLM-R дополнительно скачиваются конфигурация и токенизатор.

```sh
python3.12 -m venv .venv-comet
.venv-comet/bin/pip install -r experiments/requirements-comet.txt
.venv-comet/bin/python experiments/fetch.py comet xlmr
HF_HUB_OFFLINE=1 .venv-comet/bin/python experiments/semantic.py
```

Далее рассчитайте сводные показатели. Скрипт сверяет порядок пар с TSV и контрольные суммы файлов ответов с записью COMET. Результат сохраняется в `experiments/local/scores.json`.

```sh
python3.12 -m venv .venv-metrics
.venv-metrics/bin/pip install -r experiments/requirements-metrics.txt
.venv-metrics/bin/python -m nltk.downloader -d experiments/nltk_data wordnet
NLTK_DATA="$PWD/experiments/nltk_data" .venv-metrics/bin/python experiments/score.py
```

BLEU (13a, с учётом регистра) и TER вычисляются по корпусу в SacreBLEU. METEOR использует NLTK и WordNet, hLEPOR — пакет hLepor с отключённым повторным выделением пунктуации. Для обеих метрик слова выделяет TreebankWordTokenizer. METEOR, hLEPOR и COMET усреднены по предложениям. Меньшие значения TER и времени лучше, для остальных показателей предпочтительны большие значения. Небольшие расхождения возможны из-за аппаратной платформы и версий библиотек.
