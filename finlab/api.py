from fastapi import FastAPI, HTTPException

from finlab.report import CATEGORIES, NO_CATEGORY, Transfer, report

app = FastAPI(title="FinLab")


@app.get("/demo/report")
def demo_report(transfer: Transfer = Transfer.UNKNOWN, category: str = NO_CATEGORY):
    """Расчёт на вымышленных данных. Денежные значения в копейках."""
    if category not in CATEGORIES:
        raise HTTPException(422, "Неизвестная категория")
    return report(transfer, category)
