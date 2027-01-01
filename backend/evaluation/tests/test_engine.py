import unittest
from dataclasses import replace
from backend.evaluation.contract import EvaluationInput, Criterion, VerifiedScore, PolicyIdentity, OutcomeStatus, ContractViolation
from backend.evaluation.engine import EvaluationEngine
from backend.evaluation.motions import MotionRegistry
from backend.evaluation.provider import ProviderReply, ProviderFailure, DisabledProvider
from backend.evaluation.score import calculate_score

IDENTITY = PolicyIdentity("example-motion", "example-v1", "a" * 64, "approved-model")
ORDER = ("completeness", "accuracy", "structure", "teaching", "naturalness")

def scores(n=90):
    return tuple(Criterion(k,n,"Synthetic reason.") for k in ORDER)

class SyntheticPolicy:
    identity = IDENTITY
    def preflight(self, inp):
        return None
    def evidence_request(self, inp):
        return {"stage":"evidence","transcript":inp.transcript}
    def validate_evidence(self, inp, raw):
        if raw.get("bad"): raise ContractViolation("invalid evidence")
        return raw.get("defer")
    def grade_request(self, inp, raw):
        return {"stage":"grade","facts":raw}
    def validate_grade(self, inp, evidence, grade):
        if grade.get("bad"): raise ContractViolation("invalid grade")
    def count_request(self, inp):
        return {"stage":"count"}
    def finalize(self, inp, evidence, grade, count, model):
        if count.get("uncertain"):
            return VerifiedScore.deferred("repetition_evidence_unverified")
        return VerifiedScore(criteria=scores(), quality_cap=79, repetition_cap=85,
              grade="C+", correction="Synthetic correction.", feedback=(),
              completed_repetitions=2, reported_score=79,
              deferred_reason="rubric_method_review" if grade.get("flag") else None)

def inp(**kwargs):
    return replace(EvaluationInput("example-motion","example-v1","beginner","Synthetic exercise transcript.","en",10000,"manual"),**kwargs)

class ScoreTests(unittest.TestCase):
    def test_caps_applied_once_and_half_up(self):
        self.assertEqual(calculate_score(scores(),79,85).final_score,79)
        self.assertEqual(calculate_score(scores(),100,85).final_score,85)
        s=list(scores(80));s[-1]=Criterion("naturalness",85,"Synthetic.")
        self.assertEqual(calculate_score(tuple(s),100,100).base_score,81)
    def test_rejects_duplicate_missing_bool_out_of_range(self):
        for x in (scores()[:-1],scores()[:-1]+(scores()[0],),scores()[:-1]+(Criterion("naturalness",True,"x"),),
                  scores()[:-1]+(Criterion("naturalness",101,"x"),),scores()[:-1]+(Criterion("naturalness",50," "),)):
            with self.subTest(x=x),self.assertRaises(ContractViolation): calculate_score(x,100,100)
        for cap in (True,101,-1):
            with self.subTest(cap=cap),self.assertRaises(ContractViolation): calculate_score(scores(),cap,100)

class EngineTests(unittest.TestCase):
    def setUp(self):
        self.calls=[]
        self.registry=MotionRegistry([SyntheticPolicy()])
        self.responses={"evidence":{},"grade":{},"count":{}}
        self.model="approved-model"
        self.engine=EvaluationEngine(self.registry,self.provider)
    def provider(self, stage, request):
        self.calls.append(stage)
        return ProviderReply(self.model,self.responses[stage])
    def test_normal_three_stages_score(self):
        x=self.engine.evaluate(inp())
        self.assertEqual(self.calls,["evidence","grade","count"])
        self.assertEqual(x.status,OutcomeStatus.COMPLETED)
        self.assertEqual(x.learner_result()["overallScore"],79)
        self.assertEqual(x.diagnostic_score,79)
    def test_unknown_motion_or_version_no_fallback(self):
        for i in (inp(motion_id="other"),inp(rubric_version="other")):
            self.assertEqual(self.engine.evaluate(i).reason,"unsupported_rubric")
        self.assertEqual(self.calls,[])
    def test_bad_manifest_id_and_duplicate_registry(self):
        with self.assertRaises(ContractViolation): MotionRegistry([SyntheticPolicy(),SyntheticPolicy()])
        p=SyntheticPolicy();p.identity=replace(IDENTITY,manifest_sha256="not-a-sha")
        with self.assertRaises(ContractViolation): MotionRegistry([p])
    def test_no_speech_and_technical_stop_do_not_call(self):
        for i,reason in ((inp(transcript=" "),"no_speech"),(inp(recording_stop_reason="technical_error"),"recording_interrupted")):
            x=self.engine.evaluate(i);self.assertEqual(x.status,OutcomeStatus.DEFERRED);self.assertEqual(x.reason,reason);self.assertIsNone(x.learner_result())
        self.assertEqual(self.calls,[])
    def test_invalid_trusted_cutoff_fails_before_provider(self):
        x=self.engine.evaluate(inp(recording_stop_reason="time_limit"))
        self.assertEqual(x.reason,"invalid_input");self.assertEqual(self.calls,[])
    def test_wrong_model_stops_first_call(self):
        self.model="wrong"
        x=self.engine.evaluate(inp())
        self.assertEqual(x.status,OutcomeStatus.FAILED)
        self.assertIsNone(x.learner_result());self.assertEqual(self.calls,["evidence"])
    def test_invalid_evidence_never_grades(self):
        self.responses["evidence"]={"bad":True}
        x=self.engine.evaluate(inp())
        self.assertEqual(x.reason,"contract_rejected");self.assertEqual(self.calls,["evidence"])
    def test_invalid_grade_never_counts(self):
        self.responses["grade"]={"bad":True}
        x=self.engine.evaluate(inp())
        self.assertEqual(x.reason,"contract_rejected");self.assertEqual(self.calls,["evidence","grade"])
    def test_review_has_private_diagnostic_but_no_display(self):
        self.responses["grade"]={"flag":True}
        x=self.engine.evaluate(inp())
        self.assertEqual(x.status,OutcomeStatus.DEFERRED);self.assertEqual(x.diagnostic_score,79)
        self.assertIsNone(x.learner_result())
    def test_deferred_evidence_stops(self):
        self.responses["evidence"]={"defer":"rubric_method_review"}
        x=self.engine.evaluate(inp())
        self.assertEqual(x.status,OutcomeStatus.DEFERRED);self.assertIsNone(x.diagnostic_score)
        self.assertEqual(self.calls,["evidence"])
    def test_uncertain_count_no_score(self):
        self.responses["count"]={"uncertain":True}
        x=self.engine.evaluate(inp());self.assertEqual(x.reason,"repetition_evidence_unverified")
        self.assertIsNone(x.diagnostic_score);self.assertIsNone(x.learner_result())
    def test_provider_failure_no_retry(self):
        def stop(stage,request):
            self.calls.append(stage);raise ProviderFailure("sensitive private message")
        x=EvaluationEngine(self.registry,stop).evaluate(inp())
        self.assertEqual(x.reason,"provider_error");self.assertEqual(self.calls,["evidence"])
        self.assertNotIn("sensitive",repr(x))
    def test_disabled_provider_no_live(self):
        x=EvaluationEngine(self.registry,DisabledProvider()).evaluate(inp())
        self.assertEqual(x.reason,"provider_error")
    def test_score_mismatch_fails_closed(self):
        class P(SyntheticPolicy):
            def finalize(self,*args):
                return replace(super().finalize(*args),reported_score=90)
        x=EvaluationEngine(MotionRegistry([P()]),self.provider).evaluate(inp())
        self.assertEqual(x.reason,"contract_rejected");self.assertIsNone(x.learner_result())
    def test_sequential_calls_independent(self):
        self.responses["grade"]={"flag":True};self.assertEqual(self.engine.evaluate(inp()).status,OutcomeStatus.DEFERRED)
        self.responses["grade"]={};self.assertEqual(self.engine.evaluate(inp()).status,OutcomeStatus.COMPLETED)
        self.assertEqual(self.calls,["evidence","grade","count"]*2)

if __name__=="__main__":
    unittest.main()
