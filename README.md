# 多Agent协作智能客服工单闭环系统
## 运行步骤
1. 安装依赖：pip install -r requirements.txt
2. 编辑.env文件，填入自己的API_KEY
3. 直接运行：python main.py

## 系统功能
- 意图自动识别分类
- 内置知识库自动答疑
- 自动生成工单、部门智能分配
- SQLite数据库持久化存储工单
- 完整多Agent分工协作

## 文件说明
main.py 主程序
requirements.txt 依赖库
.env 密钥配置
customer_service.db 自动生成数据库文件