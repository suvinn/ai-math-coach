# MathCoach

중학교 2학년 1학기 수학을 **틀린 문제 중심으로 복습**하는 앱입니다. 선생님이 틀린 유형의 비슷한 문제를 골라 숙제로 내고, 막히는 문제는 **풀이 챗봇**이 함께 풀어줍니다.

> SSAFY 15기 1학기 프로젝트 · 2026.05 – 2026.06 · 2인 팀

<br>

## 주요 기능

- **숙제** — 학생 화면에는 선생님이 낸 숙제만 나옴. 나눠 풀 수 있게 고른 답을 문제마다 저장하고, 한 번 낸 문제는 다시 내지 않음. 수식은 KaTeX로 렌더링
- **힌트 먼저** — 틀리면 고른 보기의 오답 이유와 힌트를 먼저 보여 주고, 해설은 학생이 누를 때 공개
- **오답 노트** — 틀린 문제를 유형별로 모으고, 다시 풀어 맞혔는지 서버에 기록
- **선생님 화면** — 유형별 기록 보기, 범위와 난이도를 골라 뽑힌 문제를 읽어 보고 숙제 내기, 틀린 이유(개념·계산 실수·잘못 읽음) 적기, 보충 문제를 읽어 보고 골라 내기, 안 한 숙제 재출제, 끝낼 날짜를 정하면 수업일에 나눠 주는 진도 목표
- **2주 보고서** — 취약한 유형과 보충 결과를 정리하고, 풀이 칸이 있는 보충 문제를 붙여 PDF로 저장
- **풀이 챗봇** — 문제별 질문에 답하되, 수학과 무관하거나 악성인 질문과 지나치게 길어진 대화는 차단

<br>

## 추천과 챗봇 흐름

처음 보는 문제를 틀리면 그 유형이 보충 후보가 됩니다. 선생님이 유형을 열면 저장해 둔 벡터로 틀린 문제와 비슷한 새 문제를 찾아 권하는 순서로 보여 주고, 선생님이 고른 문제만 숙제에 들어갑니다. LLM은 부르지 않습니다.

```mermaid
flowchart LR
    W[틀린 문제] --> C{틀린 이유}
    C -->|실수| A[새 문제 2개]
    C -->|개념 · 확인 전| B[새 문제 3개]
    B --> K[다음 주에 새 문제 2개로 확인]
    A --> E[다 맞히면 끝]
    K --> E
```

- 추천 문제는 **반드시 같은 단원의 같은 유형 안에서만** 고릅니다. 원하는 난이도가 부족하면 같은 유형의 다른 난이도로 채웁니다.
- 이미 냈거나 푼 문제는 제외합니다.

풀이 챗봇은 질문을 LLM에 넘기기 전에 먼저 걸러냅니다.

```mermaid
flowchart LR
    Q[학생 질문] --> V{validate}
    V -->|누적 대화 2,000자 초과| B[차단 안내]
    V -->|수학 무관 · 악성 입력| B
    V -->|통과| L[llm_chat]
    L -->|답변이 너무 짧음| RT[retry_chat]
```

- 대화 길이 초과는 API를 호출하지 않고 바로 차단합니다.
- 가드레일 판단은 JSON(`block`, `reason`)으로만 받아 분기에 사용합니다.

<br>

## 데이터

| 항목 | 내용 |
|---|---|
| 범위 | 중학교 2학년 1학기 수학 · 1,770문항 (객관식 1,463 · 주관식 307) |
| 분류 | 대단원 3개 · 유형 64개 · 난이도 상/중/하 |
| 정제 | 단원·유형 분류, 객관식 보기 복구, 정답 형식 정규화, 문제 이미지 영역 분리 |
| 출처 | [AI-Hub](https://www.aihub.or.kr) 수학 교과 문제 데이터에서 중2 1학기 범위만 추려 사용 |

정제 과정은 Django 관리 명령(`import_problems`, `normalize_quiz_answers`, `dedupe_problem_assets` 등)과 [`apply_data_recovery.sh`](apply_data_recovery.sh)로 재현할 수 있습니다.

<br>

## 기술 스택

| 분야 | 기술 |
|---|---|
| Backend | Python · Django 4.2 · Django REST Framework · PostgreSQL(Supabase), 개발용 SQLite |
| AI | LangGraph · OpenAI API (답변 `gpt-6-luna`, 질문 필터·답변 검사 `gpt-5.4-mini`, `text-embedding-3-small`) · pgvector |
| Frontend | Vue 3 · Pinia · Vue Router · Vite · KaTeX |

<br>

## 역할

| 이름 | 담당 |
|---|---|
| 송수빈 ([suvinn](https://github.com/suvinn)) | 백엔드 · 데이터 · AI — 데이터 정제와 유형 분류, DB 설계, REST API, LangGraph 코칭·챗봇 파이프라인, RAG 추천 |
| 조유진 ([olaflove](https://github.com/olaflove)) | 프론트엔드 — Vue 화면 설계와 구현, UI 개선 |

<br>

## 실행 방법

```bash
# 1. 백엔드
pip install -r requirements.txt
# 프로젝트 루트에 .env 작성: SECRET_KEY, OPENAI_KEY
cd app
python manage.py migrate
python manage.py import_new_problems <문제 폴더>/1-01/problems.json <문제 폴더>/1-02/problems.json  # 그림이 있으면 --figures <문제 폴더>/figures.json
python manage.py build_vector_db      # 새 문제와 바뀐 문제만 임베딩 → DB (--check: 개수만 보기)
python manage.py runserver            # http://localhost:8000

# 챗봇을 바꾼 뒤 같은 질문으로 비교 (실제 OpenAI 호출, 결과는 evals/results/)
python manage.py eval_chat <이름>               # 한 단원만: --unit 1-02

# 2. 프론트엔드
cd front
npm install
npm run dev
```

- `.env`의 `OPENAI_KEY`에는 OpenAI 공식 API 키를 넣습니다. `app/.env`가 있으면 그 파일을 먼저 읽습니다.
- 프론트엔드는 기본으로 Vite 프록시(`/api` → `localhost:8000`)를 씁니다. API 주소를 바꾸려면 `front/.env.local`에 `VITE_API_BASE_URL`을 적습니다.
- 문제 이미지(`media/`)는 레포에 포함되어 있지 않습니다.
- `DATABASE_URL`이 없으면 SQLite(`app/db.sqlite3`)를 씁니다. 벡터 거리는 Postgres에서만 재므로, SQLite에서는 유형과 난이도만 맞춰 추천합니다.
- `scripts/`와 `src/`의 데이터 정제 코드를 쓰려면 `scripts/requirements.txt`도 설치합니다.

### 서버에 올리기

[`vercel.json`](vercel.json)이 화면(`front/`)과 서버(`app/`)를 한 Vercel 프로젝트에 올립니다. `/api`, `/admin`, `/static`은 Django가, 나머지는 Vue 화면이 받습니다. DB는 Supabase(Postgres)를 씁니다.

| 환경 변수 | 뜻 |
|---|---|
| `SECRET_KEY`, `OPENAI_KEY` | 반드시 넣습니다. |
| `DATABASE_URL` | Supabase의 Postgres 주소. Vercel에는 transaction mode(6543번 포트) 주소를 넣습니다. |
| `SIGNUP_CODE` | 이 코드를 아는 사람만 가입합니다. 비워 두면 가입이 막힙니다. |
| `VAPID_PRIVATE_KEY` | 숙제 알림을 보내는 키입니다. `python manage.py make_push_key`로 만듭니다. 비워 두면 알림을 쓰지 않습니다. |
| `DAILY_CHAT_LIMIT` | 학생 한 명의 하루 챗봇 질문 수. 기본 30개입니다. |
| `ALLOWED_HOSTS` | 직접 산 도메인을 쓸 때만 넣습니다. Vercel이 준 주소는 자동으로 채워집니다. |

DB는 처음 한 번, 그리고 모델이 바뀔 때 맥에서 준비합니다. 이때는 session mode(5432번 포트) 주소를 `DATABASE_URL`로 씁니다.

```bash
python manage.py migrate
python manage.py createcachetable     # 처음 한 번. 로그인 시도 횟수를 세는 표
python manage.py createsuperuser      # 처음 한 번. 관리자 계정
```

Supabase의 Data API는 쓰지 않으므로 끕니다. 테스트를 Postgres로 돌릴 때는 `DJANGO_DEBUG=true`를 함께 넣습니다.

관리자 계정으로 `/admin/`에 들어가면 학생별 오늘 질문 수와 이번 달 예상 비용을 보고, 하루 질문 수를 학생마다 바꿀 수 있습니다. 같은 계정으로 앱에 로그인하면 선생님 화면이 열립니다.
