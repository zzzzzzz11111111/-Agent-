import openai
import json
import sqlite3
from typing import List, Dict, Any
from dataclasses import dataclass
from enum import Enum
from datetime import datetime
import os
from dotenv import load_dotenv

# 加载环境变量
load_dotenv()
openai.api_base = os.getenv("API_BASE")
openai.api_key = os.getenv("API_KEY")

# 工单状态枚举
class TicketStatus(Enum):
    OPEN = "待处理"
    IN_PROGRESS = "处理中"
    RESOLVED = "已解决"
    CLOSED = "已关闭"

# 工单数据类
@dataclass
class Ticket:
    ticket_id: str
    user_id: str
    issue: str
    intent: str
    priority: int
    status: TicketStatus
    assigned_to: str = None
    created_at: str = None
    conversation_history: List[Dict] = None

# 数据库管理
class DatabaseManager:
    def __init__(self, db_name: str = "customer_service.db"):
        self.conn = sqlite3.connect(db_name, check_same_thread=False)
        self._init_schema()

    def _init_schema(self):
        cursor = self.conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS tickets (
                ticket_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                issue TEXT NOT NULL,
                intent TEXT NOT NULL,
                priority INTEGER DEFAULT 3,
                status TEXT NOT NULL,
                assigned_to TEXT,
                created_at TEXT NOT NULL,
                conversation_history TEXT
            )
        ''')
        self.conn.commit()

    def save_ticket(self, ticket: Ticket):
        cursor = self.conn.cursor()
        cursor.execute('''
            REPLACE INTO tickets 
            (ticket_id, user_id, issue, intent, priority, status, assigned_to, created_at, conversation_history)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            ticket.ticket_id,
            ticket.user_id,
            ticket.issue,
            ticket.intent,
            ticket.priority,
            ticket.status.value,
            ticket.assigned_to,
            ticket.created_at,
            json.dumps(ticket.conversation_history, ensure_ascii=False)
        ))
        self.conn.commit()

    def get_ticket(self, ticket_id: str) -> Ticket:
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM tickets WHERE ticket_id = ?", (ticket_id,))
        row = cursor.fetchone()
        if row:
            return Ticket(
                ticket_id=row[0],
                user_id=row[1],
                issue=row[2],
                intent=row[3],
                priority=row[4],
                status=TicketStatus(row[5]),
                assigned_to=row[6],
                created_at=row[7],
                conversation_history=json.loads(row[8])
            )
        return None

# 基础Agent
class BaseAgent:
    def __init__(self, name: str, system_prompt: str):
        self.name = name
        self.system_prompt = system_prompt

    def _call_llm(self, user_input: str) -> str:
        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": user_input}
        ]
        try:
            response = openai.ChatCompletion.create(
                model="deepseek-chat",
                messages=messages,
                temperature=0.7
            )
            return response.choices[0].message.content.strip()
        except Exception as e:
            return f"接口请求错误: {str(e)}"

# 意图识别Agent
class IntentRecognitionAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            name="意图识别Agent",
            system_prompt="你是客服意图分类专家，把用户问题只分为：账户问题、支付问题、技术故障、产品咨询、投诉建议、其他，只返回分类名称。"
        )
    def recognize(self, issue: str) -> str:
        return self._call_llm(f"用户问题：{issue}")

# 知识库检索Agent
class KnowledgeBaseAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            name="知识库Agent",
            system_prompt="匹配到问题就给解决方案，匹配不到只返回：无匹配内容"
        )
        self.kb = {
            "密码重置": "登录页点忘记密码，手机验证码即可重置",
            "退款": "退款3-5个工作日原路退回，留意支付账户"
        }
    def search(self, issue: str) -> str:
        for k,v in self.kb.items():
            if k in issue:
                return f"知识库解答：{v}"
        return "无匹配内容"

# 工单分配Agent
class TicketAssignmentAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            name="工单分配Agent",
            system_prompt="按规则分配：账户问题/支付问题→财务组，技术故障→技术组，产品咨询→客服组，投诉建议→监管组，只返回部门名称"
        )
        self.map = {
            "账户问题":"财务组",
            "支付问题":"财务组",
            "技术故障":"技术组",
            "产品咨询":"客服组",
            "投诉建议":"监管组"
        }
    def assign(self, intent: str) -> str:
        return self.map.get(intent, "客服组")

# 主系统
class CustomerServiceSystem:
    def __init__(self):
        self.db = DatabaseManager()
        self.intent_agent = IntentRecognitionAgent()
        self.kb_agent = KnowledgeBaseAgent()
        self.assign_agent = TicketAssignmentAgent()
        self.ticket_counter = self._get_max_id() + 1

    def _get_max_id(self):
        cursor = self.db.conn.cursor()
        cursor.execute("SELECT MAX(CAST(SUBSTR(ticket_id,5) AS INTEGER)) FROM tickets")
        res = cursor.fetchone()[0]
        return res if res else 0

    def handle_query(self, user_id: str, issue: str) -> Dict[str, Any]:
        intent = self.intent_agent.recognize(issue)
        kb_res = self.kb_agent.search(issue)

        res = {
            "user_id":user_id,
            "user_issue":issue,
            "intent":intent,
            "kb_result":kb_res,
            "is_create_ticket":False
        }

        if "无匹配内容" in kb_res or "技术故障" in intent or "投诉" in intent:
            tid = f"TKT-{self.ticket_counter:04d}"
            self.ticket_counter += 1

            ticket = Ticket(
                ticket_id=tid,
                user_id=user_id,
                issue=issue,
                intent=intent,
                priority=1 if "投诉" in intent else 3,
                status=TicketStatus.OPEN,
                assigned_to=self.assign_agent.assign(intent),
                created_at=datetime.now().isoformat(),
                conversation_history=[{"role":"user","content":issue}]
            )
            self.db.save_ticket(ticket)
            res["is_create_ticket"] = True
            res["ticket_info"] = {
                "ticket_id":tid,
                "assigned_to":ticket.assigned_to,
                "status":ticket.status.value
            }
        return res

if __name__ == "__main__":
    service = CustomerServiceSystem()
    print("===== 多Agent智能客服工单系统 =====")
    test1 = service.handle_query("user001","忘记密码怎么重置")
    print(json.dumps(test1,ensure_ascii=False,indent=2))

    test2 = service.handle_query("user002","APP一直登录失败")
    print(json.dumps(test2,ensure_ascii=False,indent=2))