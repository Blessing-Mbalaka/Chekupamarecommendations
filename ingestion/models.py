from institutions.models import InstitutionOwnedModel
from django.conf import settings
from django.db import models

from learning.models import Material

#The IngestedResource model represents a resource that has been ingested into the system, such as a file, website, YouTube video, or academic paper.
class IngestedResource(InstitutionOwnedModel):
    class ResourceType(models.TextChoices):
        FILE = "file", "File"
        WEBSITE = "website", "Website"
        YOUTUBE = "youtube", "YouTube"
        PAPER = "paper", "Academic Paper"
        OTHER = "other", "Other"
#The status here represents the current processing state of the ingested resource.
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSED = "processed", "Processed"
        FAILED = "failed", "Failed"

    material = models.OneToOneField(
        Material,
        on_delete=models.CASCADE,
        related_name="ingested_resource",
        null=True,
        blank=True,
    )
    resource_type = models.CharField(max_length=20, choices=ResourceType.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    source_url = models.URLField(blank=True)
    extracted_text = models.TextField(blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="ingested_resources",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.resource_type} ({self.status})"

#The ResearchRun model represents a research session initiated by a user, including the seed URL, video ID, and other parameters.
class ResearchRun(InstitutionOwnedModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        COMPLETE = "complete", "Complete"
        PARTIAL = "partial", "Partial"
        FAILED = "failed", "Failed"

    course = models.ForeignKey("learning.Course", on_delete=models.CASCADE, related_name="research_runs")
    topic = models.ForeignKey(
        "learning.Topic", on_delete=models.SET_NULL, null=True, blank=True, related_name="research_runs"
    )
    seed_url = models.URLField()
    seed_video_id = models.CharField(max_length=32)
    seed_title = models.CharField(max_length=500)
    research_query = models.CharField(max_length=500)
    requested_video_count = models.PositiveSmallIntegerField(default=10)
    topic_model = models.CharField(max_length=30, default="lda")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    error_message = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="research_runs"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


#The ResearchTheme model represents a thematic cluster identified within a research run, including its label, keywords, description, and visual representation coordinates.
class ResearchTheme(InstitutionOwnedModel):
    run = models.ForeignKey(ResearchRun, on_delete=models.CASCADE, related_name="themes")
    label = models.CharField(max_length=160)
    keywords = models.JSONField(default=list)
    description = models.TextField(blank=True)
    x = models.FloatField(default=0)
    y = models.FloatField(default=0)
    radius = models.FloatField(default=28)

    class Meta:
        ordering = ["pk"]


#The ResearchVideo model represents a video associated with a research run, including its YouTube ID, title, description, channel information, publication date, duration, thumbnail, and transcript.
class ResearchVideo(InstitutionOwnedModel):
    run = models.ForeignKey(ResearchRun, on_delete=models.CASCADE, related_name="videos")
    material = models.ForeignKey(
        Material, on_delete=models.CASCADE, related_name="research_videos", null=True, blank=True
    )
    youtube_id = models.CharField(max_length=32)
    title = models.CharField(max_length=500)
    description = models.TextField(blank=True)
    channel_title = models.CharField(max_length=255, blank=True)
    published_at = models.CharField(max_length=50, blank=True)
    duration = models.CharField(max_length=32, blank=True)
    thumbnail_url = models.URLField(blank=True)
    transcript = models.TextField(blank=True)
    transcript_status = models.CharField(max_length=40, default="missing")
    metadata = models.JSONField(default=dict, blank=True)
    themes = models.ManyToManyField(ResearchTheme, through="ResearchVideoTheme", related_name="videos")

    class Meta:
        ordering = ["pk"]
        unique_together = ("run", "youtube_id")


#The ResearchVideoTheme model represents the association between a research video and a research theme, including the weight of the theme within the video
class ResearchVideoTheme(InstitutionOwnedModel):
    video = models.ForeignKey(ResearchVideo, on_delete=models.CASCADE)
    theme = models.ForeignKey(ResearchTheme, on_delete=models.CASCADE)
    weight = models.FloatField(default=0)

    class Meta:
        unique_together = ("video", "theme")

#Apa ndirikuisa material yakaingestwa kuti yite foreign key
class ContentChunk(InstitutionOwnedModel):
    """A persisted RAG unit. Chat retrieval is intentionally limited to this table."""

    material = models.ForeignKey(Material, on_delete=models.CASCADE, related_name="content_chunks")
    research_video = models.ForeignKey(
        ResearchVideo, on_delete=models.CASCADE, related_name="content_chunks", null=True, blank=True
    )
    ordinal = models.PositiveIntegerField(default=0)
    text = models.TextField()
    content_hash = models.CharField(max_length=64, blank=True, db_index=True)
    token_count = models.PositiveIntegerField(default=0)
    page_number = models.PositiveIntegerField(null=True, blank=True)
    section_title = models.CharField(max_length=500, blank=True)
    chunking_strategy = models.CharField(max_length=80, default="legacy-fixed-window")
    embedding = models.JSONField(default=list, blank=True)
    embedding_backend = models.CharField(max_length=120, blank=True)
    embedding_model = models.CharField(max_length=120, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["material_id", "ordinal"]
        unique_together = ("material", "ordinal")

# Create your models here.


class IngestionJob(InstitutionOwnedModel):
    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        EXTRACTING = "extracting", "Extracting text"
        CHUNKING = "chunking", "Creating chunks"
        EMBEDDING = "embedding", "Generating embeddings"
        READY = "ready", "Ready"
        FAILED = "failed", "Failed"

    material = models.ForeignKey(Material, on_delete=models.CASCADE, related_name="ingestion_jobs")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.QUEUED)
    error_message = models.TextField(blank=True)
    chunk_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["material"], condition=models.Q(status__in=["queued", "extracting", "chunking", "embedding"]), name="one_active_ingestion_per_material")]
        indexes = [models.Index(fields=["status", "created_at"])]
