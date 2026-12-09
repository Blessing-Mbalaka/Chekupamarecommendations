from django.test import TestCase

from recommendations.evaluation import _personalization, _ranking_metrics


class RankingMetricTests(TestCase):
    def test_perfect_graded_ranking(self):
        metrics = _ranking_metrics([1, 2, 3], {1: 3, 2: 2, 3: 1}, 3)

        self.assertEqual(metrics["precision_at_3"], 1.0)
        self.assertEqual(metrics["recall_at_3"], 1.0)
        self.assertEqual(metrics["mrr"], 1.0)
        self.assertEqual(metrics["map_at_3"], 1.0)
        self.assertEqual(metrics["ndcg_at_3"], 1.0)

    def test_irrelevant_ranking_scores_zero(self):
        metrics = _ranking_metrics([7, 8], {1: 3}, 2)

        self.assertTrue(all(value == 0 for value in metrics.values()))

    def test_personalization_is_mean_pairwise_jaccard_distance(self):
        score = _personalization([[1, 2, 3], [2, 3, 4], [5, 6, 7]])

        self.assertAlmostEqual(score, (0.5 + 1.0 + 1.0) / 3)
