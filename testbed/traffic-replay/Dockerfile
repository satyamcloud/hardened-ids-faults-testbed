FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY replay.py .
# traffic_sample.jsonl + adv_{fgsm,pgd,cw}_*_M{1..4}.jsonl (13 files)
COPY *.jsonl ./

CMD ["python", "replay.py"]
