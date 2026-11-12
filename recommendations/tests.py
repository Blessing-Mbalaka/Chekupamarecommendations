from django.test import TestCase

from accounts.models import StudentProfile, User
from learning.models import Course, Material, Topic
from recommendations.services.engine import rank_materials, recommend_for_student


class RecommendationEngineTests(TestCase):
    def setUp(self):
        self.student = User.objects.create_user(
            username="student2",
            password="password123",
            email="student2@example.com",
        )
        StudentProfile.objects.create(
            user=self.student,
            challenges="I struggle with calculus limits and derivatives.",
        )
        self.course = Course.objects.create(code="MTH101", title="Calculus")
        self.course.students.add(self.student)
        topic = Topic.objects.create(course=self.course, title="Limits")
        self.matching = Material.objects.create(
            course=self.course,
            topic=topic,
            title="Limits Revision Guide",
            description="A guide to limits and derivatives.",
            source_origin=Material.SourceOrigin.INTERNAL,
            source_type=Material.SourceType.FILE,
            is_validated=True,
        )
        self.other = Material.objects.create(
            course=self.course,
            title="Chemistry Notes",
            description="Acids, bases, and salts.",
            source_origin=Material.SourceOrigin.EXTERNAL,
            source_type=Material.SourceType.PAPER,
            is_validated=True,
        )

    def test_recommendation_prefers_matching_material(self):
        recommendations = recommend_for_student(
            self.student,
            course=self.course,
            query_text="I need help understanding limits.",
            limit=2,
        )

        self.assertEqual(recommendations[0], self.matching)

    def test_rank_details_are_auditable(self):
        ranked = rank_materials(
            [self.matching, self.other],
            profile_text="limits derivatives",
            use_semantic=False,
            limit=2,
        )

        self.assertEqual(ranked[0].material, self.matching)
        self.assertGreater(ranked[0].score, 0)
        self.assertTrue(any("BM25" in reason for reason in ranked[0].reasons))

    def test_mmr_can_prefer_a_less_redundant_second_item(self):
        duplicate = Material.objects.create(
            course=self.course,
            title="Limits and Derivatives Revision Guide",
            description="Limits and derivatives practice guide.",
            is_validated=True,
        )
        diverse = Material.objects.create(
            course=self.course,
            title="Calculus Applications",
            description="Calculus limits used in motion and optimization.",
            is_validated=True,
        )

        ranked = rank_materials(
            [self.matching, duplicate, diverse],
            profile_text="calculus limits derivatives applications",
            use_semantic=False,
            diversity_lambda=0.55,
            limit=2,
        )

        self.assertIn(diverse, [item.material for item in ranked])

# Create your tests here.
