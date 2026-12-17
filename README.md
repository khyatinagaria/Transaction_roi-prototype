# Transaction ROI Framework

Gives every transaction an itemised receipt: what it cost, how it ended, what that outcome was worth, and its ROI.

All sample data, rates, values and penalties are synthetic and illustrative.

## Run

Needs Python 3.10 or newer.

As a Streamlit app:

    pip install -r requirements.txt
    streamlit run streamlit_app.py

Or as a small local server that needs only PyYAML: double-click `run.bat` on Windows, or run `python server.py`.

Tests: `pip install pytest`, then `python -m pytest`

## Deploy on Streamlit Community Cloud

At share.streamlit.io choose Create app, pick this repository and set the main file to `streamlit_app.py`. Each visitor gets a separate copy of the data, and uploads are not saved.

## Views

| View | What it answers |
|---|---|
| Overview | Are we making money, where is it lost, and what should we fix first? How sure are we? |
| Try a chat | What would the receipt for this real conversation look like? |
| Receipts | Why did this one transaction make or lose money? |
| Replay | How does net return move as transactions arrive? (A replay of sample data, not a live feed) |
| What if | What happens if a penalty, rate or rule changes? |
| Add industry | Can it handle an industry it has never seen? |

## Layout

| Path | Purpose |
|---|---|
| `roi_engine/config.py` | Loads, validates and versions the YAML configs |
| `roi_engine/engine.py` | Classify, cost, value, ROI, aggregate, rank fixes. Contains no industry names |
| `roi_engine/transcript.py` | Turns a raw chat into transactions, using phrases in `adapters/` |
| `configs/` | One YAML per industry and version |
| `data/` | Synthetic transactions, made by `generate_data.py` |
| `demo_upload/` | A seventh industry to add from the screen |
| `api.py` | Request handlers shared by both ways of running it |
| `streamlit_app.py` | Streamlit entry point |
| `server.py` | Local web server (standard library) |
| `web/` | The interface: plain HTML, CSS and JavaScript |

## Change a rate or penalty

Never edit an old version. Add a new file with a new `version` and `effective_from`. Older transactions keep using the older version.

## Design choices

- ROI = (value - cost) / cost. Penalties are negative values. If cost is zero, ROI is shown as n/a.
- Group ROI = total net return / total cost, not an average of ROIs.
- A loop is counted from the third attempt in the window. The first two keep their own outcome.
- Shared costs are split per industry per day by usage, so the parts add up to the daily amount.
- "Fix these first" compares each failure with the average success of the same type. It is an upper bound and leaves out the cost of the fix.

- "How sure are we?" moves every value and penalty by the chosen percentage, all in the helpful or all in the harmful direction. It is a worst and best case, not a probability.
- Try a chat reads outcomes from customer behaviour: asking again, complaining or saying thanks. With no signal, the result is unclassified.

## Known limits

Chat reading uses English phrase lists and word overlap, so it misses sarcasm, unusual wording and silent failures. Token use is estimated from text length.

Batch CSV input, one currency, no database or login. Outcome signals such as `answer_correct` are expected in the input. In production they would come from QA sampling, customer feedback or later events.
