PROFILE = {
    "title": "晨芦洗衣房·洗涤设备手册问答",
    "summary": "晨芦团洗中心按直营网点和操作人权限检索日常交接手册，保留可对照的原文出处。",
    "direction": "会话检索与文档访问控制",
    "object": "分店洗涤设备日常检查手册与对话记录",
    "outcome": "带出处、版本与拒答状态的手册引用",
    "workflow": [
        "07:30 店长清点滨河、塔东两店的日常操作说明和当前印发页。",
        "08:00 领班用本人账号查本店洗涤剂补领卡和绒屑盒登记页。",
        "08:15 接续上一问时，系统复核同一操作人、会话序号和可访问的手册快照。",
        "08:25 原样引用匹配句并标出章节和页码；无足够证据时建议现场核对。",
        "09:00 收回旧交接页，当前快照立即使旧会话承接标识失效。",
        "10:00 复核新印发页，在变化记录中记录网点并重新提问。",
    ],
}

RECORDS = [
    {"id": "CL-H-LINT", "kind": "manual", "branch": "滨河", "operators": ["demo-viewer", "river-lead"],
     "title": "滨河一楼干衣区交接册", "section": "绒屑盒记录", "page": 6, "edition": "2026-11",
     "tags": ["绒屑盒", "棉絮", "过滤网", "清洁", "交接"],
     "text": "设备静止后由当班人员依照现场图示取放绒屑盒。完毕在班次记录表登记机号、姓名、时间和是否复位。"},
    {"id": "CL-H-DETERGENT", "kind": "manual", "branch": "滨河", "operators": ["demo-viewer", "river-lead"],
     "title": "滨河团单洗涤用品册", "section": "洗涤剂补领", "page": 3, "edition": "2026-11",
     "tags": ["洗涤剂", "补领", "领用", "批号", "单据"],
     "text": "补领洗涤剂先核对机旁用品卡的名称与批号，在 L-07 补领单登记后交本班领用员签收。"},
    {"id": "CL-T-LINT", "kind": "manual", "branch": "塔东", "operators": ["east-lead"],
     "title": "塔东干衣区点检册", "section": "绒屑盒交割", "page": 11, "edition": "2026-10",
     "tags": ["绒屑盒", "棉絮", "过滤网", "清洁", "时间"],
     "text": "当班领班在仓台盒盖卡上记录日期，现场巡视员签名后再把卡放回工位。"},
    {"id": "CL-H-LEAD", "kind": "manual", "branch": "滨河", "operators": ["river-lead"],
     "title": "滨河复核员值班手册", "section": "洗涤剂异常回签", "page": 15, "edition": "2026-11",
     "tags": ["洗涤剂", "批号", "复核"],
     "text": "领班将异常回签连同用品卡副页封入当日留档夹。"},
]
POLICY = {"principals": {"demo-viewer": ["滨河"], "river-lead": ["滨河"], "east-lead": ["塔东"]},
          "cutoff": 2, "enabled": True}
OTHER_POLICY = {**POLICY, "principals": {**POLICY["principals"], "demo-viewer": []}}
COMMANDS = {"remember_answer": "按账号保存一次已引用回答供当前对话继续",
            "withdraw_manual": "从下一手册快照撤下旧页"}
DEMOS = [
    ({"branch": "滨河", "text": "绒屑盒清洁交接在哪里登记"}, "CL-H-LINT"),
    ({"branch": "滨河", "text": "洗涤剂补领的批号和单据怎么填写"}, "CL-H-DETERGENT"),
    ({"branch": "塔东", "text": "绒屑盒清洁交接"}, None),
    ({"branch": "滨河", "text": "今天下雨吗"}, None),
]

VIEWER_COMMANDS = {"remember_answer"}
