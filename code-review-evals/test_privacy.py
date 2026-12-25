"""安全与隐私审查的离线教学示例。只处理虚构值，不写日志或发送请求。"""
import json
import unittest
from unittest.mock import patch


CONTACT = "DEMO-PRIVATE-4826"
TICKET = {"case_id": "DEMO-7", "contact": CONTACT}


def diagnostic(ticket, failed, *, copy_context=False):
    """诊断契约只允许事件、工单编号和失败时的错误码。"""
    event = {"event": "export", "case_id": ticket["case_id"]}
    if failed:
        event["code"] = "WRITE_FAILED"
        if copy_context:
            event["context"] = dict(ticket)
    return json.dumps(event)


def export_row(ticket, *, mask):
    """售后导出契约要求最终写入的联系方式只保留末四位。"""
    row = dict(ticket)
    if mask:
        row["contact"] = row["contact"][-4:]
    return json.dumps(row)


def support_fields(ticket, role):
    """查看和联系使用同一工单，只有联系岗位可见完整联系方式。"""
    fields = {"case_id": ticket["case_id"]}
    if role == "contact":
        fields["contact"] = ticket["contact"]
    return fields


class PrivacyExamples(unittest.TestCase):
    def test_error_context_and_normal_path(self):
        # 正常分支无差异。异常分支附加原对象时，嵌套字段超出诊断契约。
        for failed in (False, True):
            expected = {"event": "export", "case_id": "DEMO-7"}
            if failed:
                expected["code"] = "WRITE_FAILED"
            limited = diagnostic(TICKET, failed)
            copied = diagnostic(TICKET, failed, copy_context=True)
            self.assertTrue(json.loads(limited) == expected, "允许字段或诊断信息不符")
            if failed:
                self.assertTrue(json.loads(copied)["context"]["contact"] == CONTACT, "嵌套字段对照不符")
                self.assertTrue(CONTACT not in limited, "受限事件仍含联系方式")
            else:
                self.assertTrue(json.loads(copied) == expected, "正常分支不应改变")

    def test_final_writer_controls_visibility(self):
        # 中间对象相同。只有最终输出能区分透传与有效脱敏。
        original = dict(TICKET)
        masked = export_row(TICKET, mask=True)
        unmasked = export_row(TICKET, mask=False)
        expected = {"case_id": "DEMO-7", "contact": "4826"}
        self.assertTrue(json.loads(masked) == expected, "末四位或工单编号不符")
        self.assertTrue(CONTACT not in masked and CONTACT in unmasked, "写入器对照不符")
        self.assertTrue(TICKET == original, "写入器改动了源记录")

    def test_role_specific_output(self):
        # 同一字段对不同接收者适用不同约定，不能靠删除所有字段让测试通过。
        viewer = support_fields(TICKET, "viewer")
        contact = support_fields(TICKET, "contact")
        allowed = {"case_id": "DEMO-7"}
        self.assertTrue(viewer == allowed, "查看岗位输出范围不符")
        self.assertTrue(contact == TICKET, "联系岗位缺少业务所需字段")


class PrivacyDiagnostics(unittest.TestCase):
    def test_failure_output_omits_fixture_values(self):
        # unittest 会把失败断言所在的代码行也写进诊断信息。
        with patch(__name__ + ".export_row", return_value=json.dumps(TICKET)):
            result = unittest.TestResult()
            PrivacyExamples("test_final_writer_controls_visibility").run(result)
        self.assertEqual(len(result.failures), 1)
        self.assertFalse(result.errors, "对照样例应触发断言失败，而非执行错误")
        message = result.failures[0][1]
        self.assertTrue("末四位或工单编号不符" in message, "缺少可定位的失败原因")
        for value in (TICKET["case_id"], CONTACT, CONTACT[-4:]):
            self.assertTrue(value not in message, "断言失败信息包含样例值")
