# BizDrive MCP 서버

로컬 LLM에서 예약과 운행 기록을 다루는 선택 기능이다. `uv sync` 후 MCP 클라이언트에 등록한다.

```json
{
  "mcpServers": {
    "bizdrive": {
      "command": "uv",
      "args": ["--directory", "<저장소>/mcp", "run", "server.py"],
      "env": { "BIZDRIVE_API_URL": "http://localhost:8000", "BIZDRIVE_EMPLOYEE": "김민지", "BIZDRIVE_ROLE": "EMPLOYEE" }
    }
  }
}
```
