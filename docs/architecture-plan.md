# **AG-UI × A2UI を利用したチャットアプリケーションのアーキテクチャ設計**

このアプリケーションでは、**AG-UIをエージェントとフロントエンド間のイベント通信層、A2UIをエージェントが生成するインタラクティブUIの表現層**として分離する設計を推奨します。

特に重要なのは、AG-UIとA2UIを競合するプロトコルとして扱わないことです。

- **AG-UI**：エージェントの実行状態、メッセージ、ツール実行、ユーザー介入などを伝達する。
- **A2UI**：エージェントが提示する選択画面、フォーム、確認画面などのUI構造を表現する。
- **FastAPI**：AG-UIイベントの配信、A2UIペイロードの受け渡し、ユーザー回答の保存・再送を担当する。
- **React**：AG-UIイベントを状態に反映し、A2UIを安全にレンダリングする。
- **Google ADK**：LLMとの対話、エージェント実行、ツール呼び出しを担当する。
- **SQLite**：会話、実行状態、ユーザー回答、UI定義、成果物を永続化する。

推奨する全体構成は次のとおりです。

## **システムアーキテクチャ**

**React + Vite**

Tailwind CSS / shadcn/ui

Sidebar

Chat

Artifacts

**AG-UI Event Client + A2UI Renderer**

イベント処理 / UI生成 / 回答送信

HTTP + SSE

AG-UIイベントストリーム

**FastAPI Backend**

**AG-UI Adapter**

イベント変換・配信

**A2UI Service**

UI定義・検証

**Agent Service**

ADK実行管理

**Artifact Service**

成果物の抽出・保存

Python API / ADK

**Google ADK**

Agent / Tool

llama-server

**SQLite**

Sessions / Messages

UI / Artifacts / Logs

**設計上の推奨事項：** MVPではWebSocketではなくSSE（Server-Sent Events）を採用します。エージェントからブラウザへのイベントはSSE、ユーザーからエージェントへの入力・回答は通常のHTTP POSTとすることで、実装とデバッグを簡潔にできます。

## **1. プロトコル設計：AG-UI × A2UI**

### **1.1 バージョンの選択**

最初に注意したい点があります。A2UIはプロトコルのバージョンによってメッセージ形式や対応レンダラーが異なります。

2026年12月時点で、公開リポジトリには次の情報があります。

| 項目                  | 状況                   |
| ------------------- | -------------------- |
| AG-UI               | 1.0                  |
| A2UI                | 1.0仕様                |
| A2UI v0.9           | 旧安定プロトコル系列           |
| A2UI React Renderer | 対応バージョンを確認して導入する必要あり |

A2UI v1.0はJSONストリームを使い、`createSurface`、`updateComponents`、`updateDataModel`などでUIを段階的に構築します。v0.9とは互換性を前提にしないでください。

[image](https://www.google.com/s2/favicons?domain=https://github.com\&sz=32)

GitHub+3



参照先：

- [AG-UI GitHub](https://github.com/ag-ui-protocol/ag-ui?utm_source=chatgpt.com)
- [A2UI GitHub](https://github.com/a2ui-project/a2ui?utm_source=chatgpt.com)
- [A2UI v1.0 Protocol Specification](https://a2ui.org/specification/v1.0-a2ui/?utm_source=chatgpt.com)
- [AG-UI Event Reference](https://docs.ag-ui.com/concepts/events?utm_source=chatgpt.com)

**推奨：** 最初からA2UI v1.0に統一し、React Rendererのバージョンもv1.0対応のものに固定します。もし利用するReact Rendererがv0.9.1までしか対応していない場合は、MVPではv0.9.1に統一し、バックエンド・フロントエンド双方でバージョンを固定してください。

### **1.2 AG-UIイベントの責務**

AG-UIのイベントは大きく8つのファミリーに分かれています。

| イベント                   | 用途         | フロントエンドの処理       |
| ---------------------- | ---------- | ---------------- |
| `RUN_STARTED`          | Agent実行開始  | ローディング表示         |
| `RUN_FINISHED`         | Agent実行完了  | ローディング解除         |
| `RUN_ERROR`            | Agent実行エラー | エラー表示            |
| `STEP_STARTED`         | 処理ステップ開始   | 進捗表示             |
| `STEP_FINISHED`        | 処理ステップ終了   | 進捗更新             |
| `TEXT_MESSAGE_START`   | メッセージ開始    | assistantメッセージ作成 |
| `TEXT_MESSAGE_CONTENT` | テキストチャンク   | ストリーミング追記        |
| `TEXT_MESSAGE_END`     | メッセージ終了    | メッセージ確定          |
| `TOOL_CALL_START`      | ツール開始      | ツール実行中表示         |
| `TOOL_CALL_ARGS`       | 引数ストリーム    | 引数表示（必要な場合）      |
| `TOOL_CALL_END`        | ツール呼び出し終了  | 実行状態更新           |
| `TOOL_CALL_RESULT`     | ツール結果      | 結果表示             |
| `STATE_SNAPSHOT`       | 状態全体       | 状態置換             |
| `STATE_DELTA`          | 状態差分       | JSON Patch適用     |
| `CUSTOM`               | 拡張イベント     | 独自処理             |

[image](https://www.google.com/s2/favicons?domain=https://github.com\&sz=32)

GitHub+2

AG-UIの標準イベントはそのまま使用し、A2UIのメッセージを独自イベントとして運搬する構成にします。

例えば次のようにします。

```json
{
  "type": "CUSTOM",
  "name": "a2ui.message",
  "value": {
    "version": "1.0",
    "message": {
      "createSurface": {
        "surfaceId": "surface_001",
        "catalogId": "chat-ui"
      }
    }
  }
}
```

これはAG-UI標準のイベント形式に独自の拡張名を追加する設計例です。実際のシリアライズは使用するAG-UI SDKの`CustomEvent`モデルに合わせます。

イベントの責務を次のように固定します。

- AG-UI：通信・実行状態・メッセージ・ツール実行のライフサイクル。
- A2UI：UIの構造・データ・操作定義。
- FastAPI：A2UIメッセージをAG-UIイベントとして配信。
- React：受信したA2UIメッセージをRendererに渡す。

### **1.3 A2UIによるラジオボタンUI**

例えば、エージェントがユーザーに実装方式を選択させるケースです。

**Assistant**

ユーザー入力待ち

実装方針を選択してください。選択結果に応じて処理を進めます。

**実装方式の選択**

**SSE方式**

HTTPストリーミングでイベントを受信

**WebSocket方式**

双方向通信を1接続で実現

**ハイブリッド方式**

SSE受信＋HTTP POST送信

この方式で進める上記はUIの動作イメージです。実アプリではA2UI Rendererが同等のUIを生成します。

実際のA2UIでは、Reactコンポーネントを直接生成するのではなく、A2UIのコンポーネントカタログに登録されたラジオグループを参照します。

v1.0の概念に沿ったペイロードの例を示します。

```json
{
  "createSurface": {
    "surfaceId": "choice_001",
    "catalogId": "chat-ui"
  }
}
```

コンポーネント定義：

```json
{
  "updateComponents": {
    "surfaceId": "choice_001",
    "components": [
      {
        "id": "root",
        "component": {
          "Column": {
            "children": {
              "explicitList": ["title", "choices", "submit"]
            }
          }
        }
      },
      {
        "id": "title",
        "component": {
          "Text": {
            "text": {
              "literalString": "実装方式を選択してください"
            }
          }
        }
      },
      {
        "id": "choices",
        "component": {
          "RadioGroup": {
            "options": {
              "path": "/options"
            },
            "value": {
              "path": "/selected"
            }
          }
        }
      },
      {
        "id": "submit",
        "component": {
          "Button": {
            "child": "submit_label",
            "action": {
              "name": "submit_choice"
            }
          }
        }
      }
    ]
  }
}
```

上記は構造を示す概念例です。`RadioGroup`や`Button`のプロパティ名・子要素の指定は、実際に採用するA2UIバージョンとカタログに合わせて実装してください。特に独自カタログを定義する場合は、Renderer側の型とサーバー側のスキーマを一致させます。

データモデルの例：

```json
{
  "updateDataModel": {
    "surfaceId": "choice_001",
    "value": {
      "options": [
        {"value": "sse", "label": "SSE"},
        {"value": "websocket", "label": "WebSocket"},
        {"value": "hybrid", "label": "Hybrid"}
      ],
      "selected": null,
      "questionId": "question_001"
    }
  }
}
```

重要なのは、UI定義と回答データを分離することです。

- `updateComponents`：画面構造
- `updateDataModel`：選択肢や選択状態
- `action`：ユーザー操作の通知

この分離によって、選択肢の更新とUI構造の更新を独立して行えます。

[image](https://www.google.com/s2/favicons?domain=https://github.com\&sz=32)

GitHub+1



### **1.4 ユーザー回答の送信フロー**

A2UIの`action`を受け取り、バックエンドの回答APIに渡す構成にします。

SQLiteGoogle ADKFastAPIReact A2UI RendererUserSQLiteGoogle ADKFastAPIReact A2UI RendererUserUI生成要求A2UI payload validationUI定義保存AG-UI CUSTOM (A2UI)RadioGroup表示選択・SubmitPOST /actions回答保存回答をAgentへ渡す処理再開AG-UI eventsSSEイベントチャット更新

回答APIの設計：

`POST /api/threads/{thread_id}/actions`

```json
{
  "run_id": "run_001",
  "surface_id": "choice_001",
  "action": {
    "name": "submit_choice",
    "context": {
      "questionId": "question_001",
      "selected": "sse"
    }
  }
}
```

バックエンドでは以下を検証します。

1. 対象スレッドと実行IDが存在する。
2. Surfaceが対象スレッドに属している。
3. 回答待ち状態である。
4. `questionId`が有効である。
5. 選択値が許可された候補に含まれている。
6. 同一Actionが二重実行されていない。

検証後、SQLiteに回答を保存し、ADKに回答を渡します。

**重要：** A2UIのActionはユーザー操作の表現であり、エージェント実行の再開・中断管理そのものではありません。そこはバックエンドの実行管理層が担当します。

また、ユーザー確認が必要な操作（ファイル削除、外部サービスへの送信など）は、単なる選択UIではなく、バックエンドで承認状態を管理してください。

## **2. ディレクトリ構成とデータモデル**

### **2.1 推奨ディレクトリ構成**

最初はモノレポ構成にします。

```plaintext
agent-chat/
│
├── backend/
│   ├── pyproject.toml
│   ├── uv.lock
│   ├── .env
│   │
│   └── app/
│       ├── main.py
│       │
│       ├── api/
│       │   ├── threads.py
│       │   ├── messages.py
│       │   ├── runs.py
│       │   ├── actions.py
│       │   └── artifacts.py
│       │
│       ├── agent/
│       │   ├── factory.py
│       │   ├── runner.py
│       │   ├── prompts.py
│       │   ├── tools.py
│       │   └── model.py
│       │
│       ├── protocols/
│       │   ├── agui/
│       │   │   ├── encoder.py
│       │   │   ├── events.py
│       │   │   └── stream.py
│       │   │
│       │   └── a2ui/
│       │       ├── schemas.py
│       │       ├── validator.py
│       │       ├── catalog.py
│       │       └── adapter.py
│       │
│       ├── services/
│       │   ├── thread_service.py
│       │   ├── message_service.py
│       │   ├── run_service.py
│       │   ├── action_service.py
│       │   └── artifact_service.py
│       │
│       ├── db/
│       │   ├── database.py
│       │   ├── models.py
│       │   └── migrations/
│       │
│       └── core/
│           ├── config.py
│           └── security.py
│
├── frontend/
│   ├── package.json
│   ├── bun.lock
│   ├── vite.config.ts
│   ├── components.json
│   │
│   └── src/
│       ├── app/
│       │   ├── App.tsx
│       │   └── routes.tsx
│       │
│       ├── components/
│       │   ├── layout/
│       │   │   ├── AppShell.tsx
│       │   │   ├── Sidebar.tsx
│       │   │   ├── ChatPane.tsx
│       │   │   └── ArtifactPane.tsx
│       │   │
│       │   ├── chat/
│       │   │   ├── MessageList.tsx
│       │   │   ├── MessageItem.tsx
│       │   │   ├── ChatInput.tsx
│       │   │   └── ToolCallView.tsx
│       │   │
│       │   ├── a2ui/
│       │   │   ├── A2UIHost.tsx
│       │   │   ├── A2UIActionHandler.ts
│       │   │   └── catalog.ts
│       │   │
│       │   └── artifacts/
│       │       ├── ArtifactViewer.tsx
│       │       ├── MarkdownPreview.tsx
│       │       └── CodeViewer.tsx
│       │
│       ├── hooks/
│       │   ├── useAGUI.ts
│       │   ├── useChat.ts
│       │   └── useArtifacts.ts
│       │
│       ├── stores/
│       │   ├── chatStore.ts
│       │   └── layoutStore.ts
│       │
│       ├── lib/
│       │   ├── api.ts
│       │   ├── agui-client.ts
│       │   └── event-reducer.ts
│       │
│       └── types/
│           ├── agui.ts
│           ├── a2ui.ts
│           └── chat.ts
│
├── data/
│   └── chat.db
│
└── README.md
```

### **2.2 SQLiteのテーブル設計**

最低限、次の7テーブルを用意します。

**ER構造**

**threads**

id / title / created_at / updated_at

**messages**

id / thread_id / role / content

**runs**

id / thread_id / status

**a2ui_surfaces**

id / run_id / definition

**artifacts**

id / message_id / content

**actions**

id / surface_id / payload

**agent_events**

id / run_id / seq / event

各テーブルの役割：

| テーブル            | 目的                     |
| --------------- | ---------------------- |
| `threads`       | チャットセッション管理            |
| `messages`      | ユーザー・Assistantの会話履歴    |
| `runs`          | Agent実行状態管理            |
| `a2ui_surfaces` | A2UI UI定義とデータ          |
| `actions`       | ユーザー選択・操作の記録           |
| `artifacts`     | Markdown、HTML、コード等の成果物 |
| `agent_events`  | AG-UIイベントの履歴・再送        |

特に`agent_events`はMVPでも用意しておくことを推奨します。SSE接続が切断された場合、イベントを再送できるようになるためです。

#### **SQLAlchemyモデルの主要部分**

```python
# db/models.py

from datetime import datetime, timezone
from sqlalchemy import (
    String, Text, DateTime, ForeignKey,
    Integer, JSON, UniqueConstraint
)
from sqlalchemy.orm import (
    DeclarativeBase, Mapped, mapped_column
)


def now():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Thread(Base):
    __tablename__ = "threads"

    id: Mapped[str] = mapped_column(
        String, primary_key=True
    )
    title: Mapped[str] = mapped_column(
        String, default="New Chat"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now
    )


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[str] = mapped_column(
        String, primary_key=True
    )
    thread_id: Mapped[str] = mapped_column(
        ForeignKey("threads.id")
    )
    role: Mapped[str] = mapped_column(String)
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now
    )


class AgentRun(Base):
    __tablename__ = "runs"

    id: Mapped[str] = mapped_column(
        String, primary_key=True
    )
    thread_id: Mapped[str] = mapped_column(
        ForeignKey("threads.id")
    )
    status: Mapped[str] = mapped_column(String)
    last_event_seq: Mapped[int] = mapped_column(
        Integer, default=0
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now
    )


class AgentEvent(Base):
    __tablename__ = "agent_events"

    id: Mapped[str] = mapped_column(
        String, primary_key=True
    )
    run_id: Mapped[str] = mapped_column(
        ForeignKey("runs.id")
    )
    seq: Mapped[int] = mapped_column(Integer)
    event_type: Mapped[str] = mapped_column(String)
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now
    )

    __table_args__ = (
        UniqueConstraint("run_id", "seq"),
    )
```

実際には、残りの3テーブルも以下の構造で追加します。

```sql
CREATE TABLE a2ui_surfaces (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    message_id TEXT,
    version TEXT NOT NULL,
    catalog_id TEXT NOT NULL,
    status TEXT NOT NULL,
    definition JSON NOT NULL,
    data_model JSON,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE actions (
    id TEXT PRIMARY KEY,
    thread_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    surface_id TEXT NOT NULL,
    action_name TEXT NOT NULL,
    payload JSON NOT NULL,
    status TEXT NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(id)
);

CREATE TABLE artifacts (
    id TEXT PRIMARY KEY,
    thread_id TEXT NOT NULL,
    message_id TEXT,
    run_id TEXT,
    title TEXT NOT NULL,
    type TEXT NOT NULL,
    language TEXT,
    content TEXT NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);
```

補足：

- `actions.id`はクライアント側で生成するUUIDとし、再送時の二重処理防止に使います。
- `actions.status`は`pending`、`accepted`、`rejected`、`processed`などを定義します。
- `a2ui_surfaces.status`は`active`、`awaiting_input`、`completed`、`cancelled`などにします。
- `runs.status`は`running`、`waiting_input`、`completed`、`failed`、`cancelled`を定義します。
- `agent_events.seq`はRun単位の連番にします。

SQLiteでは`JSON`型の宣言は可能ですが、内部的にはJSON文字列として格納する設計を基本とします。

また、開発初期から`PRAGMA foreign_keys=ON`、WALモード、適切なインデックスを設定してください。

### **2.3 API設計**

REST APIは次の構成を推奨します。

| Method | Endpoint                      | 機能            |
| ------ | ----------------------------- | ------------- |
| POST   | `/api/threads`                | 新規チャット        |
| GET    | `/api/threads`                | チャット一覧        |
| GET    | `/api/threads/{id}`           | チャット詳細        |
| DELETE | `/api/threads/{id}`           | チャット削除        |
| GET    | `/api/threads/{id}/messages`  | 履歴取得          |
| POST   | `/api/threads/{id}/runs`      | Agent実行開始     |
| GET    | `/api/runs/{id}/events`       | AG-UI SSE受信   |
| POST   | `/api/threads/{id}/actions`   | A2UI Action送信 |
| POST   | `/api/runs/{id}/cancel`       | 実行キャンセル       |
| GET    | `/api/threads/{id}/artifacts` | 成果物一覧         |
| GET    | `/api/artifacts/{id}`         | 成果物取得         |
| PATCH  | `/api/artifacts/{id}`         | 成果物更新         |

Agent実行開始：

`POST /api/threads/{id}/runs`

```json
{
  "message": "FastAPIとReactでチャットアプリを作りたい",
  "attachments": []
}
```

レスポンス：

```json
{
  "run_id": "run_001",
  "thread_id": "thread_001",
  "events_url": "/api/runs/run_001/events"
}
```

ここでHTTPリクエストとイベントストリームを分離するのがポイントです。

### **2.4 SSEの実装**

Python側ではAG-UI Python SDKを利用します。

公式SDKはPydanticベースのイベント定義とSSE向けエンコーダーを提供しています。

[image](https://www.google.com/s2/favicons?domain=https://github.com\&sz=32)

GitHub+1



```bash
cd backend

uv add fastapi uvicorn sqlalchemy aiosqlite
uv add ag-ui-protocol
uv add google-adk
uv add pydantic-settings
```

SSEエンドポイントのイメージ：

```python
# api/runs.py

import asyncio
from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from ag_ui.encoder import EventEncoder

router = APIRouter()


@router.get("/runs/{run_id}/events")
async def stream_events(run_id: str):

    encoder = EventEncoder()

    async def event_generator():
        # run_idに対応するイベントキューを取得
        queue = await get_run_event_queue(run_id)

        while True:
            try:
                event = await asyncio.wait_for(
                    queue.get(),
                    timeout=15
                )

                yield encoder.encode(event)

                if event.type in ("RUN_FINISHED", "RUN_ERROR"):
                    break

            except asyncio.TimeoutError:
                yield ": keep-alive\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        }
    )
```

`get_run_event_queue`はアプリケーション側で実装するイベント購読処理です。このコードは配信の骨格であり、再接続時のイベント再生、認証、キューのクリーンアップは追加が必要です。

フロントエンドはAG-UIの公式TypeScript SDKを優先し、イベントの解析・状態管理を自作しない方針を推奨します。

なお、標準のブラウザ`EventSource`はPOSTに対応しないため、今回のようにPOSTでRunを開始し、その後SSEを購読する構成では、`fetch`によるSSE読み取り、またはAG-UIのHTTP+SSE対応クライアントを使用します。

## **3. LLM・Google ADK・llama-serverの接続**

今回の構成で技術的に最も注意したい部分です。

llama-serverがOpenAI互換APIを提供しているなら、Google ADKからOpenAI互換モデルとして呼び出す構成を検討できます。

```plaintext
React
  |
  | AG-UI
  v
FastAPI
  |
  v
Agent Runner
  |
  v
Google ADK
  |
  v
LiteLLM / OpenAI-compatible adapter
  |
  v
llama-server
localhost:9931
```

ただし、Google ADKの標準的なGeminiモデル設定と、OpenAI互換エンドポイントは同じではありません。ADKの対応するモデルアダプターを使用する必要があります。

導入候補は次のとおりです。

- `google-adk`
- `litellm`
- `ag-ui-protocol`

### **3.1 llama-serverの接続設定例**

llama-serverのOpenAI互換APIが利用可能な場合、概念的には次のような設定になります。

```python
# agent/model.py

from google.adk.models.lite_llm import LiteLlm

model = LiteLlm(
    model="openai/local-model",
    api_base="http://localhost:9931/v1",
    api_key="local",
)
```

ここで`local-model`は、実際にllama-serverが返すモデルIDに合わせます。

エンドポイントの動作確認：

```bash
curl http://localhost:9931/v1/models
```

次にChat Completionsの動作を確認します。

```bash
curl http://localhost:9931/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer local" \
  -d '{
    "model": "local-model",
    "messages": [
      {"role": "user", "content": "こんにちは"}
    ],
    "stream": true
  }'
```

注意点は、ADK内部でのストリーミング形式とllama-serverのストリーミング形式が一致するとは限らないことです。

したがって、次のように責務を分けます。

1. llama-serverからADKがLLM出力を取得する。
2. ADK Runnerがイベントを生成する。
3. Agent AdapterがイベントをAG-UI形式に変換する。
4. FastAPIがSSEとして配信する。

LLMの生レスポンスをそのままAG-UIとして配信する設計にはしません。

### **3.2 Agentの設計**

Agentには最低限、次の3種類の機能を持たせます。

| 機能                  | 役割                   |
| ------------------- | -------------------- |
| Chat Agent          | 通常の対話                |
| UI Generation       | A2UI UI定義の生成         |
| Artifact Generation | Markdown・HTML・コードの生成 |

最初から3つのAgentに分割する必要はありません。MVPでは単一Agentに3種類の出力能力を与え、後から分離できるようにします。

出力形式は次のように区別します。

```plaintext
通常の回答
  → TEXT_MESSAGE_CONTENT

インタラクティブUI
  → CUSTOM (a2ui.message)

成果物
  → CUSTOM (artifact.created)
```

成果物イベントはアプリケーション独自の拡張として扱います。成果物の保存自体はバックエンドが行います。

## **4. 画面・状態管理設計**

### **4.1 3ペインのレイアウト**

デスクトップでは3ペイン、タブレット・スマートフォンでは表示領域を切り替える方式にします。

**Agent Chat**

New Chat

RECENT

AG-UIの実装

A2UIの設計

Pythonの質問

API設計

AG-UIの実装

A2UIを使って選択UIを実装したい。

Assistant

実装方式を選択してください。

◉ SSE

○ WebSocket

○ Hybrid

メッセージを入力...

Artifacts

Preview

Code

Architecture

Generated artifact

Preview area

レイアウトの概念図。実際の幅はユーザー操作で調整可能。

推奨する幅の初期値：

| ペイン      | 初期幅   | 最小幅   |
| -------- | ----- | ----- |
| Sidebar  | 250px | 200px |
| Chat     | 残りの領域 | 400px |
| Artifact | 420px | 300px |

実装にはCSS Gridを使います。

```css
.app-shell {
  display: grid;
  grid-template-columns:
    var(--sidebar-width)
    minmax(400px, 1fr)
    var(--artifact-width);

  width: 100%;
  height: 100dvh;
  overflow: hidden;
}

.app-shell.sidebar-collapsed {
  grid-template-columns:
    0
    minmax(400px, 1fr)
    var(--artifact-width);
}

.app-shell.artifact-collapsed {
  grid-template-columns:
    var(--sidebar-width)
    minmax(400px, 1fr)
    0;
}

@media (max-width: 900px) {
  .app-shell {
    display: flex;
  }

  .sidebar,
  .artifact-pane {
    display: none;
  }

  .chat-pane {
    flex: 1;
    min-width: 0;
  }
}
```

スマートフォンではサイドバーとArtifactをドロワーまたは全画面表示に変更します。

### **4.2 Reactの状態管理**

状態管理にはZustandを推奨します。

理由は次のとおりです。

- AG-UIイベントを受け取るたびにメッセージを更新できる。
- ストリーミング中の状態をコンポーネント間で共有できる。
- A2UI SurfaceとArtifactsを独立して管理できる。
- ペインの開閉状態を永続化できる。

状態の設計：

```typescript
interface ChatState {
  activeThreadId: string | null;

  threads: Thread[];
  messages: Message[];

  activeRunId: string | null;
  runStatus:
    | "idle"
    | "running"
    | "waiting_input"
    | "completed"
    | "error";

  a2uiSurfaces: Record<string, A2UISurfaceState>;

  artifacts: Artifact[];
  activeArtifactId: string | null;

  sidebarOpen: boolean;
  artifactOpen: boolean;
}
```

AG-UIイベントはReducerで一元管理します。

```typescript
function handleAGUIEvent(event: AGUIEvent) {
  switch (event.type) {

    case "RUN_STARTED":
      store.setRunStatus("running");
      break;

    case "TEXT_MESSAGE_START":
      store.createAssistantMessage(event.messageId);
      break;

    case "TEXT_MESSAGE_CONTENT":
      store.appendMessage(
        event.messageId,
        event.delta
      );
      break;

    case "TEXT_MESSAGE_END":
      store.finalizeMessage(event.messageId);
      break;

    case "CUSTOM":
      if (event.name === "a2ui.message") {
        store.processA2UI(event.value);
      }

      if (event.name === "artifact.created") {
        store.addArtifact(event.value);
      }
      break;

    case "RUN_FINISHED":
      store.setRunStatus("completed");
      break;

    case "RUN_ERROR":
      store.setRunStatus("error");
      break;
  }
}
```

これは状態更新の概念例です。実際にはAG-UI SDKが提供するイベント型を利用し、イベントの重複・順序・不正な状態遷移も検証します。

### **4.3 A2UI Rendererの組み込み**

ここは今回の学習目的に直結する部分です。

公式React Rendererとして、`@a2ui/react`と`@a2ui/web_core`が提供されています。

```bash
cd frontend

bun add @a2ui/react @a2ui/web_core
```

2026年12月時点の公式パッケージ情報では、React Rendererはv1.0を含む複数バージョンのSurfaceを処理できます。

[image](https://www.google.com/s2/favicons?domain=https://github.com\&sz=32)

GitHub+2



最小構成のイメージ：

```typescript
import { useMemo } from "react";

import { MessageProcessor } from "@a2ui/web_core";

import {
  A2uiSurface
} from "@a2ui/react";

import {
  basicCatalog
} from "@a2ui/web_core/catalogs/basic/v1";


export function A2UIHost({
  messages,
  surfaceId
}: {
  messages: unknown[];
  surfaceId: string;
}) {

  const processor = useMemo(
    () => new MessageProcessor([basicCatalog]),
    []
  );

  // 実装では受信済みの新規メッセージだけを
  // processor.processMessages() に渡す。

  return (
    <A2uiSurface
      surface={processor.getSurface(surfaceId)}
    />
  );
}
```

上記は初期化・描画の概念例です。実際のAPIは採用するnpmバージョンの型定義に合わせてください。特に`MessageProcessor`のSurface購読とActionの受け取りは、公式React Shellの実装を参照してください。

実装時に重要なことは次の3点です。

1. `MessageProcessor`を毎回作り直さない。
2. SSEで受信したA2UIメッセージを順番に処理する。
3. SurfaceのActionをFastAPIの回答APIに接続する。

React側の処理フローは次のとおりです。

```plaintext
SSE Event
   |
   v
AG-UI Event Parser
   |
   v
CUSTOM / a2ui.message
   |
   v
A2UI MessageProcessor
   |
   v
A2UI Surface
   |
   v
Native React Components
   |
   v
User Action
   |
   v
FastAPI POST /actions
```

A2UIがレンダリングするUIは、アプリケーションが許可したコンポーネントだけに制限します。

特に次のような実装は避けてください。

- LLM生成HTMLをそのままDOMに挿入する。
- LLM生成JavaScriptを実行する。
- 任意の外部URLをiframeに読み込む。
- A2UIのAction名を無検証でバックエンドの関数名として実行する。

A2UIのセキュリティ設計は、実行可能コードではなく宣言的なデータを利用することにあります。

[image](https://www.google.com/s2/favicons?domain=https://github.com\&sz=32)

GitHub+2



### **4.4 Artifactの抽出・保存ルール**

Artifactはチャットメッセージとは別のエンティティとして管理することを推奨します。

表示対象は次の3種類です。

| 種類       | 表示方法                | 例                   |
| -------- | ------------------- | ------------------- |
| Markdown | Preview / Source    | 設計書                 |
| HTML     | Preview / Source    | Web UI              |
| Code     | Syntax Highlighting | Python / TypeScript |

抽出方式は2種類を併用します。

**方式A：明示的なArtifact生成**

エージェントが成果物生成ツールを呼び出したとき、Artifact Serviceが保存します。

```json
{
  "type": "artifact.created",
  "value": {
    "artifactId": "artifact_001",
    "title": "FastAPI API Design",
    "type": "code",
    "language": "python",
    "content": "from fastapi import FastAPI\n..."
  }
}
```

こちらを正式な成果物生成方法にします。

**方式B：Markdownコードフェンスの自動抽出**

通常のAssistantメッセージ内に次のようなコードフェンスが出現した場合、フロントエンドまたはバックエンドの抽出処理でArtifact候補にします。

````markdown
```python
from fastapi import FastAPI

app = FastAPI()
```
````

ただし、すべてのコードフェンスをArtifactにすると、短いサンプルコードまで大量に右ペインに表示されます。

そのため、以下のルールを推奨します。

| 条件               | 処理         |
| ---------------- | ---------- |
| 明示的なArtifact生成   | 必ず保存       |
| HTML全文の生成        | Artifact候補 |
| 長いコードブロック        | Artifact候補 |
| 短いコード例           | チャット内に表示   |
| Markdownドキュメント生成 | Artifact候補 |
| 通常の文章            | チャットのみ     |

Artifact Serviceのインターフェース：

```python
class ArtifactService:

    async def create(
        self,
        thread_id: str,
        message_id: str,
        artifact_type: str,
        title: str,
        content: str,
        language: str | None = None
    ):
        ...

    async def list_by_thread(
        self,
        thread_id: str
    ):
        ...

    async def get(
        self,
        artifact_id: str
    ):
        ...
```

**重要な設計判断：** LLMの出力から成果物を推測するだけではなく、明示的な`create_artifact`ツールをAgentに提供してください。

これによって、Artifacts風の右ペインを安定して実現できます。

HTMLプレビューはsandbox付きiframeを利用し、スクリプト実行権限を必要最小限にします。MarkdownはHTMLサニタイズを行ってから表示します。

## **5. 実装ステップ：MVPから拡張へ**

おすすめは7段階です。

## **開発ロードマップ**

1. **Phase 1：基盤構築**

   最優先

   FastAPI / React / SQLite / llama-server疎通
2. **Phase 2：通常チャット**

   会話保存・ストリーミング・履歴表示
3. **Phase 3：AG-UI統合**

   Run Lifecycle / Message / Tool Events
4. **Phase 4：A2UI統合**

   Renderer / RadioGroup / Action / 回答再送
5. **Phase 5：Artifacts**

   Markdown / HTML / Code Preview
6. **Phase 6：3ペイン完成**

   Sidebar / Responsive / Layout State
7. **Phase 7：耐障害性・拡張**

   再接続 / イベント再生 / 承認 / キャンセル

### **Phase 1：基盤構築**

まずは各コンポーネントが単独で動く状態を作ります。

Backend：

```bash
mkdir agent-chat
cd agent-chat

mkdir backend frontend data

cd backend
uv init
uv add fastapi uvicorn sqlalchemy aiosqlite
uv add ag-ui-protocol google-adk litellm
```

Frontend：

```bash
cd ../frontend

bun create vite . --template react-ts

bun add zustand
bun add @a2ui/react @a2ui/web_core

bun add react-markdown remark-gfm
bun add rehype-sanitize
```

Tailwind CSSとshadcn/uiも導入します。

検証ポイント：

- FastAPIの`/health`が応答する。
- ReactからFastAPIにアクセスできる。
- SQLiteにテーブルを作成できる。
- llama-serverの`/v1/models`にアクセスできる。
- ADKからローカルLLMに問い合わせできる。

### **Phase 2：通常チャット**

この段階ではAG-UIの全イベントやA2UIをまだ実装しません。

最低限の機能：

- 新規スレッド作成
- チャット履歴取得
- メッセージ送信
- LLMのストリーミング応答
- メッセージ永続化

検証ポイント：

- 連続した会話で履歴が維持される。
- ブラウザを再読み込みしても履歴が残る。
- 長い回答が途中で欠落しない。

### **Phase 3：AG-UI統合**

ここからAG-UIイベントに切り替えます。

最初に実装するイベントは次の6種類で十分です。

1. `RUN_STARTED`
2. `TEXT_MESSAGE_START`
3. `TEXT_MESSAGE_CONTENT`
4. `TEXT_MESSAGE_END`
5. `RUN_FINISHED`
6. `RUN_ERROR`

その後、Tool CallとStateイベントを追加します。

検証ポイント：

- Runの開始・終了が正確に認識できる。
- ストリーミング中にメッセージが更新される。
- Run Errorが適切に画面に反映される。
- SSEを切断して再接続したとき、イベントの欠落を検出できる。

### **Phase 4：A2UI統合**

ここが今回の最重要学習フェーズです。

最初はラジオボタンだけを実装します。

実装順序：

1. A2UIのMessageProcessorを初期化。
2. A2UIのBasic Catalogを読み込む。
3. AgentからA2UI JSONを生成。
4. FastAPIでスキーマ検証。
5. AG-UI `CUSTOM`イベントで配信。
6. ReactでSurfaceをレンダリング。
7. Actionを受け取りSQLiteに保存。
8. Agentに回答を渡して処理再開。

検証ポイント：

- LLMが生成したUIが正しく描画される。
- 選択値が正確に取得できる。
- 不正な選択値をバックエンドで拒否できる。
- 回答後にAgentが続きの応答を返せる。
- 同じActionが複数回届いても二重処理しない。

### **Phase 5：Artifacts**

まずは明示的なArtifact生成ツールを追加します。

```python
def create_artifact(
    title: str,
    content: str,
    artifact_type: str,
    language: str | None = None
):
    """
    Agentから呼び出される成果物生成ツール。
    """

    # ArtifactServiceに保存
    # artifact.createdイベントを発行

    return {
        "success": True,
        "title": title,
        "type": artifact_type
    }
```

その後、次の順で表示機能を実装します。

1. Markdown Preview
2. Markdown Source
3. Code Viewer
4. HTML Preview
5. Artifact一覧と切り替え
6. Artifact更新・再生成

### **Phase 6：3ペイン完成**

最後にUIを仕上げます。

- Sidebar開閉
- Artifact Pane開閉
- チャット切り替え
- 選択中Artifactの維持
- ペイン幅の変更
- モバイルレイアウト
- レイアウト設定の永続化

### **Phase 7：耐障害性・拡張**

本格利用に向けて以下を追加します。

- SSE Last-Event-IDによる再接続
- Run単位のイベント連番
- Agent実行キャンセル
- Actionの冪等性
- Tool Callの進捗表示
- Human-in-the-loop承認
- A2UI Surfaceのライフサイクル管理
- 実行タイムアウト
- 複数Runの排他制御

## **6. 実装時に特に注意すべき技術的ポイント**

### **6.1 ADKとHuman-in-the-loopの実行管理**

今回のアプリでは、エージェントが質問を表示した後、ユーザーが回答するまで処理を待機する必要があります。

ここでは、ADKの実行状態とアプリケーションのRun状態を分離してください。

例えば：

RUNNINGWAITING_INPUTCOMPLETEDFAILEDCANCELLEDA2UI QuestionUser ActionSuccessErrorCancelCancel

おすすめは、MVPでは以下の方式です。

1. Agentが質問を生成する。
2. FastAPIがA2UI Surfaceを保存する。
3. Runを`waiting_input`に変更する。
4. Agentの現在の実行を終了する。
5. ユーザーが回答する。
6. FastAPIが回答を保存する。
7. 同じADKセッションに回答を追加してAgentを再実行する。

つまり、**プロセスを無期限に停止させるのではなく、会話状態を永続化して再実行する方式**です。

ADKのセッション状態とSQLiteのアプリケーション状態の対応関係を明確にしてください。

また、Agentが外部ツールを実行する前に承認を要求する場合は、質問への回答とツール実行の承認を区別します。

### **6.2 A2UIをLLMに生成させる方法**

LLMに毎回A2UIの複雑なJSONを直接生成させると、構文エラーや未対応コンポーネントが発生しやすくなります。

おすすめは次の2段階方式です。

**LLMの出力**

```json
{
  "kind": "radio_question",
  "question": "実装方式を選択",
  "options": [
    {"value": "sse", "label": "SSE"},
    {"value": "ws", "label": "WebSocket"}
  ]
}
```

**Backend UI Compiler**

JSON Schema検証・コンポーネント許可リスト確認

**A2UI Transport Messages**

createSurface / updateComponents / updateDataModel

**React A2UI Renderer**

この方式なら、LLMにA2UIプロトコル全体を正確に生成させる必要がありません。

将来的にはA2UI Agent SDKを導入し、LLMにコンポーネントカタログを学習させる方法もあります。

関連パッケージ：

- Python：`a2ui-core`
- Python：`a2ui-agent-sdk`
- Python：`a2ui-adk`
- React：`@a2ui/react`
- React Core：`@a2ui/web_core`

A2UI側にはADKとの統合を意識したパッケージも用意されています。

[image](https://www.google.com/s2/favicons?domain=https://github.com\&sz=32)

GitHub+2



### **6.3 イベントの永続化と再接続**

SSEでは接続が切断される可能性があります。

そのため、次のようなイベント連番を導入します。

```json
{
  "run_id": "run_001",
  "seq": 15,
  "type": "TEXT_MESSAGE_CONTENT",
  "messageId": "msg_001",
  "delta": "こんにちは"
}
```

再接続時には、最後に受信したイベント番号以降を取得します。

```plaintext
GET /api/runs/run_001/events
Last-Event-ID: 14
```

バックエンドは`seq > 14`のイベントを再送します。

ただし、AG-UIイベントの`seq`はアプリケーション独自の永続化メタデータとして管理し、標準イベントのフィールドと混同しないようにします。

また、再送による二重表示を防ぐため、フロントエンドにも処理済みイベントIDの管理を実装します。

## **7. 推奨する技術選定まとめ**

| レイヤー              | 推奨技術                      |
| ----------------- | ------------------------- |
| Backend           | FastAPI                   |
| Python管理          | uv                        |
| AG-UI Python      | `ag-ui-protocol`          |
| Agent Framework   | Google ADK                |
| Local LLM Adapter | LiteLLM                   |
| LLM Server        | llama-server              |
| Database          | SQLite                    |
| ORM               | SQLAlchemy 2.x            |
| Frontend          | React + TypeScript + Vite |
| Package Manager   | bun                       |
| Styling           | Tailwind CSS              |
| UI Components     | shadcn/ui                 |
| State Management  | Zustand                   |
| AG-UI Client      | AG-UI TypeScript SDK      |
| A2UI Renderer     | `@a2ui/react`             |
| A2UI Core         | `@a2ui/web_core`          |
| Markdown          | react-markdown            |
| HTML Sanitization | DOMPurify等                |
| Code Highlight    | Shiki等                    |
| Streaming         | HTTP + SSE                |

参考ドキュメント：

[AG-UI Logo PNG Vector (SVG) Free Download](https://images.openai.com/static-rsc-4/DneDmBXaMnW6WCtn1adRungjUoF2k34mWHqOyjFy29ydlb6f_UVAC-LMwUidXC1lBXY2ZdcQ1fbtkG6Z_gAX0HjHhwZbuV5tMnPzDxACAyXqyuw6SeTNEzAj7I-VTCFICkNZO3JrFreJ4zORG1VudUWP2uk7UzZAAw82NacPWcY?purpose=inline)

**AG-UI**

イベントプロトコル・Python SDK・SSE

[公式ドキュメント](https://docs.ag-ui.com/?utm_source=chatgpt.com)[GitHub Repository](https://github.com/ag-ui-protocol/ag-ui?utm_source=chatgpt.com)

[Getting Started with A2UI: Your First Component | A2UI.sh](https://images.openai.com/static-rsc-4/hfYTf5p55eINeJWcA_xlDadc20JGRJJYi3BiyQiJfG6nSDXBaGOm-vcY6QnnLo0a9XhP2ngcKqsCHYFUc-EwDuKavGlQsTAcwi1c2lPbwcHoVL3ZQUotXSC44D3Oq3DERlJ4vXKjgoBIOv9rNgPQwNlTp4F2DdYp5F9WO4oWVKI?purpose=inline)

**A2UI**

UIプロトコル・コンポーネント・Renderer

[公式サイト](https://a2ui.org/?utm_source=chatgpt.com)[GitHub Repository](https://github.com/a2ui-project/a2ui?utm_source=chatgpt.com)

[How does Google Agent Development Kit compare to other AI...](https://images.openai.com/static-rsc-4/LtM2JSbmZQ7xAWBfRot3krlHN8xAQ6TnkTkBAENRj-llijhI0Tdr3Bh78mh7uynyrmkyfANcSRTRpmlS0n7IWVlYX_WkTGpysNGPbqwBLihJPRmrd_-ZiIwvwGbcDN-whrnkRSrF4nwCp-mOHgj_rY4HkvqnnMua52nu6si1WOg?purpose=inline)

**Google ADK**

Agent実行・セッション・ツール

[公式ドキュメント](https://google.github.io/adk-docs/?utm_source=chatgpt.com)[LiteLLM連携](https://adk.dev/agents/models/litellm/?utm_source=chatgpt.com)

[GitHub - marwin1991/profile-technology-icons: 📋 😄 Add icons to your GitHub profile using this generator  😄 📋 · GitHub](https://images.openai.com/static-rsc-4/GzKB8nClRbwfSYY5MPgo0ibQGzw7QhwEd_NGQpd8PqRcgBD5MAzwqWkeqAKczNlYa1qIVuHFHfXGhnsPTDLYuGP8SyAdPb7LHZuUeSNvoBrkWx-IYeqvJp3Fy0BCvb8TODc5hQd8d6Q2ZJWReVNOI0HBZ5lq6CJYKMTljzXfh-I?purpose=inline)

**shadcn/ui**

フロントエンドUIコンポーネント

[公式ドキュメント](https://ui.shadcn.com/?utm_source=chatgpt.com)

## **8. 最終的な推奨実装順序**

私なら、次の順番で開発します。

| 優先度 | 実装項目                | 完了条件                |
| --- | ------------------- | ------------------- |
| P0  | llama-server × ADK  | ローカルLLMから回答取得       |
| P0  | FastAPI × SQLite    | 会話の保存と取得            |
| P0  | React × SSE         | ストリーミング表示           |
| P1  | AG-UI               | 標準イベントで状態同期         |
| P1  | A2UI React Renderer | ラジオボタン描画            |
| P1  | A2UI Action         | 回答保存・Agent再実行       |
| P2  | Artifact Service    | Markdown・HTML・コード保存 |
| P2  | 3ペインUI              | 開閉・切り替え             |
| P3  | 再接続・承認              | 実用レベルの耐障害性          |

MVP完成の判定基準

以下の一連のシナリオが動けば、今回の目的であるAG-UIとA2UIの基本的な統合は達成できています。

1. ユーザーが新規チャットを作成する。
2. メッセージを入力する。
3. llama-server上のLLMがADK経由で応答する。
4. FastAPIがAG-UIイベントをSSEで配信する。
5. Reactがストリーミングテキストを表示する。
6. AgentがA2UIのラジオボタンUIを生成する。
7. ReactのA2UI RendererがUIを表示する。
8. ユーザーが選択肢を選ぶ。
9. ActionがFastAPIに送信されSQLiteに保存される。
10. ADK Agentが回答を受け取って処理を再開する。
11. AgentがMarkdownまたはコードのArtifactを生成する。
12. 右ペインにArtifactが表示される。
13. ブラウザを再読み込みしても会話とArtifactが復元される。

**最も重要な設計判断は、AG-UIのイベント処理、A2UIのUI処理、ADKの実行管理、Artifact管理を独立したサービスにすることです。**

この分離を維持すれば、将来LangGraphなど別のAgent Frameworkに変更しても、React側のAG-UI・A2UI実装を大きく変更する必要がありません。

また、A2UIを単なるラジオボタン表示の仕組みとして終わらせず、後からテキスト入力、日付選択、承認画面、データテーブル、グラフなどを追加できる構造にしておくと、学習用プロジェクトとしても発展性があります。
