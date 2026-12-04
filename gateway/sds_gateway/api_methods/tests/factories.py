"""Test factories for API methods models.

This module provides factory classes for creating test instances of Django models
used in the API methods. It includes factories for Dataset and File models, as well
as utilities for mocking MinIO operations during testing.

The factories use the factory_boy library to generate realistic test data with
faker providers, making tests more robust and realistic.
"""

from pathlib import Path
from unittest.mock import MagicMock
from unittest.mock import patch

from django.core.files.base import ContentFile
from factory import Faker as FactoryFaker
from factory import LazyAttribute
from factory import LazyFunction
from factory import Sequence
from factory import SubFactory
from factory import post_generation
from factory.django import DjangoModelFactory
from faker import Faker as FakerInstance

from sds_gateway.api_methods.federation.registry_challenge import (
    hash_registry_challenge_token,
)
from sds_gateway.api_methods.helpers.temporal_filtering import drf_rf_filename_from_ms
from sds_gateway.api_methods.models import Capture
from sds_gateway.api_methods.models import Dataset
from sds_gateway.api_methods.models import File
from sds_gateway.api_methods.models import ItemType
from sds_gateway.api_methods.models import Keyword
from sds_gateway.api_methods.models import RegistryApplication
from sds_gateway.api_methods.models import UserSharePermission
from sds_gateway.users.tests.factories import UserFactory

# Standalone Faker for LazyFunction callbacks (not FactoryFaker from factory_boy)
_faker = FakerInstance()


class DatasetFactory(DjangoModelFactory):
    """Factory for creating Dataset instances for testing.

    This factory creates realistic Dataset objects with automatically generated
    test data. It uses faker providers to generate random but realistic values
    for fields like names, descriptions, and metadata.

    The factory creates a complete Dataset with all required fields populated,
    including a default owner (User), metadata fields, and proper relationships.

    Attributes:
        uuid: Automatically generated UUID4 identifier
        name: Random sentence with 3 words (e.g., "The quick brown")
        abstract: Random text up to 200 characters
        description: Random text up to 500 characters
        doi: Random UUID4 for DOI identifier
        authors: Fixed list of test authors ["John Doe", "Jane Smith"]
        license: Fixed value "MIT"
        institutions: Fixed list ["Example University"]
        release_date: Random datetime
        repository: Random URL
        version: Integer number
        website: Random URL
        provenance: Fixed dict {"source": "test"}
        citation: Fixed dict {"title": "Test Dataset"}
        other: Fixed dict {"notes": "Test dataset"}
        owner: Automatically created User instance
        is_deleted: Fixed value False
        is_public: Fixed value False

    Post-generation Hooks:
        keywords: Creates Keyword instances after Dataset creation.
                 Pass keyword names as a list:
                 DatasetFactory(keywords=["RF", "capture"])
                 Pass None to skip keyword creation: DatasetFactory(keywords=None)

    Example:
        # Create a basic dataset with default keywords
        dataset = DatasetFactory()

        # Create a dataset with custom owner
        user = UserFactory()
        dataset = DatasetFactory(owner=user)

        # Create a public dataset
        dataset = DatasetFactory(is_public=True)

        # Create a dataset with custom keywords
        dataset = DatasetFactory(keywords=["custom", "keywords"])

        # Create a dataset without keywords
        dataset = DatasetFactory(keywords=None)
    """

    uuid = FactoryFaker("uuid4")
    name = FactoryFaker("sentence", nb_words=3)
    abstract = FactoryFaker("text", max_nb_chars=200)
    description = FactoryFaker("text", max_nb_chars=500)
    doi = FactoryFaker("uuid4")
    authors = ["John Doe", "Jane Smith"]
    license = "MIT"
    institutions = ["Example University"]
    release_date = FactoryFaker("date_time")
    repository = FactoryFaker("url")
    version = 1
    website = FactoryFaker("url")
    provenance = {"source": "test"}
    citation = {"title": "Test Dataset"}
    other = {"notes": "Test dataset"}
    owner = SubFactory(UserFactory)
    is_deleted = False
    is_public = False

    @post_generation
    def keywords(self, create, extracted, **kwargs):
        """Create Keyword instances for the dataset after creation.

        This post-generation hook creates Keyword objects associated with this
        dataset. By default, it creates three keywords: "RF", "capture", "analysis".

        Args:
            create: Boolean indicating if the object is being created
            extracted: Value passed to the factory for keywords parameter.
                      If a list is provided, those keyword names will be used.
                      If None is provided, no keywords will be created.
                      If not provided, default keywords will be created.
            **kwargs: Additional keyword arguments

        Example:
            # Default keywords
            dataset = DatasetFactory()  # Creates "RF", "capture", "analysis"

            # Custom keywords
            dataset = DatasetFactory(keywords=["custom", "test"])

            # No keywords
            dataset = DatasetFactory(keywords=None)
        """
        if not create:
            return

        # If extracted is None, skip keyword creation entirely
        if extracted is None:
            return

        # Use extracted keywords or default keywords
        keyword_names = extracted or ["RF", "capture", "analysis"]

        # Create Keyword instances
        for keyword_name in keyword_names:
            keyword, _created = Keyword.objects.get_or_create(name=keyword_name)
            keyword.datasets.add(self)

    class Meta:
        model = Dataset


class FileFactory(DjangoModelFactory):
    """Factory for creating File instances for testing.

    This factory creates realistic File objects that represent files stored in
    the system. It generates test data for file metadata and creates a Django
    ContentFile for the actual file content.

    The factory creates files with realistic metadata including size, checksums,
    and proper file extensions. It also handles the creation of the Django file
    field with test content.

    Attributes:
        uuid: Automatically generated UUID4 identifier
        directory: Fixed path "/files/test/"
        name: Random filename with .h5 extension (e.g., "data_123.h5")
        media_type: Fixed value "application/x-hdf5"
        permissions: Fixed value "rw-r--r--"
        size: Random integer between 1000 and 1000000 bytes
        sum_blake3: Random SHA256 hash for file checksum
        owner: Automatically created User instance
        is_deleted: Fixed value False
        file: Django ContentFile with test content (created in post_generation)

    Example:
        # Create a basic file
        file = FileFactory()

        # Create a file with custom owner
        user = UserFactory()
        file = FileFactory(owner=user)

        # Create a file with custom name
        file = FileFactory(name="custom_data.h5")

        # Create a file associated with a dataset
        dataset = DatasetFactory()
        file = FileFactory(dataset=dataset)
    """

    uuid = FactoryFaker("uuid4")
    directory = "/files/test/"
    name = FactoryFaker("file_name", extension="h5")
    media_type = "application/x-hdf5"
    permissions = "rw-r--r--"
    size = FactoryFaker("random_int", min=1000, max=1000000)
    sum_blake3 = FactoryFaker("sha256")
    owner = SubFactory(UserFactory)
    is_deleted = False

    @post_generation
    def file(self, create, extracted, **kwargs):
        """Generate a Django ContentFile for the file field.

        This post-generation hook creates a Django ContentFile object that
        simulates the actual file content. The ContentFile is created with
        test content and the filename from the factory.

        Args:
            create: Boolean indicating if the object is being created
            extracted: Any extracted value passed to the factory
            **kwargs: Additional keyword arguments

        Note:
            This method is automatically called by factory_boy after the
            File instance is created. It ensures that the file field
            contains a valid Django ContentFile object.
        """
        if not create:
            return

        if extracted:
            self.file = extracted
        else:
            # Create a simple file content
            content = b"test file content"
            self.file = ContentFile(content, name=self.name)

    class Meta:
        model = File


class CaptureFactory(DjangoModelFactory):
    class Meta:
        model = Capture

    channel = FactoryFaker("word")
    capture_type = "drf"
    top_level_dir = LazyFunction(lambda: _faker.file_path(depth=2).replace("/", "_"))
    owner = SubFactory(UserFactory)
    name = FactoryFaker("slug")
    index_name = "captures-drf"


class DRFDataFileFactory(DjangoModelFactory):
    """Factory for DRF data file instances used in tests.

    Creates file metadata plus a Django ContentFile for content. Includes
    checksums, sizes, and extensions; wires the file field for uploads.
    """

    uuid = FactoryFaker("uuid4")
    directory = LazyAttribute(
        lambda obj: f"/files/{obj.owner.email}/{obj.capture.top_level_dir}/"
    )
    name = Sequence(lambda n: drf_rf_filename_from_ms(1000 + n * 1000))
    media_type = "application/x-hdf5"
    permissions = "rw-r----"
    size = FactoryFaker("random_int", min=1000, max=1000000)
    sum_blake3 = FactoryFaker("sha256")
    owner = SubFactory(UserFactory)
    capture = SubFactory(CaptureFactory)
    is_deleted = False

    @post_generation
    def file(self, create, extracted, **kwargs):
        if not create:
            return
        if extracted:
            self.file = extracted
        else:
            content = b"test drf file content"
            self.file = ContentFile(content, name=self.name)

    class Meta:
        model = File


class UserSharePermissionFactory(DjangoModelFactory):
    """Factory for creating UserSharePermission instances for testing.

    This factory creates realistic UserSharePermission objects that represent
    sharing relationships between users and items (datasets, captures, files).

    Attributes:
        owner: User who owns the item being shared
        shared_with: User who is being granted access
        item_type: Type of item being shared (DATASET, CAPTURE)
        item_uuid: UUID of the item being shared
        is_enabled: Whether the permission is active
        message: Optional message from the owner
        is_deleted: Whether the permission is soft-deleted

    Example:
        # Create a basic share permission
        permission = UserSharePermissionFactory()

        # Create a share permission for a specific dataset
        dataset = DatasetFactory()
        user = UserFactory()
        permission = UserSharePermissionFactory(
            item_type=ItemType.DATASET,
            item_uuid=dataset.uuid,
            shared_with=user
        )

        # Create a disabled share permission
        permission = UserSharePermissionFactory(is_enabled=False)
    """

    owner = SubFactory(UserFactory)
    shared_with = SubFactory(UserFactory)
    item_type = FactoryFaker(
        "random_element", elements=[ItemType.DATASET, ItemType.CAPTURE]
    )
    item_uuid = FactoryFaker("uuid4")
    is_enabled = True
    message = FactoryFaker("sentence", nb_words=5)
    is_deleted = False

    class Meta:
        model = UserSharePermission


class MockMinIOContext:
    """Context manager for mocking MinIO operations without creating actual objects.

    This context manager provides a clean way to mock MinIO client operations
    during testing. It patches the MinIO client to return dummy data instead
    of performing actual MinIO operations, making tests faster and more reliable.

    The context manager mocks three key MinIO operations:
    - fget_object: Simulates downloading a file from MinIO
    - get_object: Simulates getting an object with streaming capability
    - stat_object: Simulates getting file metadata

    When used as a context manager, it automatically patches the MinIO client
    on entry and restores the original client on exit.

    Attributes:
        file_content: The dummy content to return for MinIO operations
        mock_client: The MagicMock object that replaces the real MinIO client
        mock_patcher: The patch object used to replace get_minio_client

    Example:
        # Basic usage with default content
        with MockMinIOContext():
            file = FileFactory()
            content = download_file(file)  # Returns default dummy content

        # Usage with custom content
        with MockMinIOContext(b"custom file content"):
            file = FileFactory()
            content = download_file(file)  # Returns "custom file content"

        # Usage with multiple files
        with MockMinIOContext(b"file1 content"):
            file1 = FileFactory()
        with MockMinIOContext(b"file2 content"):
            file2 = FileFactory()
    """

    def __init__(self, file_content: bytes | None = None):
        """Initialize the MockMinIOContext.

        Args:
            file_content: Optional custom content for MinIO operations.
                         Defaults to b"dummy minio file content" if not provided.
        """
        self.file_content = file_content or b"dummy minio file content"
        self.mock_client = None
        self.mock_patcher = None

    def __enter__(self):
        """Set up MinIO mocking when entering the context.

        This method:
        1. Creates a MagicMock object to replace the MinIO client
        2. Configures the mock to simulate MinIO operations
        3. Patches the get_minio_client function to return the mock
        4. Returns the mock client for potential further configuration

        Returns:
            MagicMock: The mock MinIO client that replaces the real client
        """
        # Create a mock MinIO client
        self.mock_client = MagicMock()

        # Mock the fget_object method to simulate downloading a file
        def mock_fget_object(bucket_name, object_name, file_path):
            # Write dummy content to the file path
            Path(file_path).write_bytes(self.file_content)

        self.mock_client.fget_object.side_effect = mock_fget_object

        # Mock the get_object method to return a mock response
        mock_response = MagicMock()
        mock_response.stream.return_value = [self.file_content]
        mock_response.close.return_value = None
        mock_response.release_conn.return_value = None
        self.mock_client.get_object.return_value = mock_response

        # Mock the stat_object method to return file metadata
        mock_stat = MagicMock()
        mock_stat.size = 1024  # Default size
        mock_stat.content_type = "application/octet-stream"
        self.mock_client.stat_object.return_value = mock_stat

        # Start patching
        self.mock_patcher = patch(
            "sds_gateway.api_methods.utils.minio_client.get_minio_client"
        )
        mock_get_client = self.mock_patcher.start()
        mock_get_client.return_value = self.mock_client

        return self.mock_client

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Clean up MinIO mocking when exiting the context.

        This method stops the patch that was started in __enter__, restoring
        the original get_minio_client function.

        Args:
            exc_type: Exception type if an exception occurred
            exc_val: Exception value if an exception occurred
            exc_tb: Exception traceback if an exception occurred
        """
        if self.mock_patcher:
            self.mock_patcher.stop()


def create_file_with_minio_mock(
    file_content: bytes | None = None, **file_kwargs
) -> File:
    """Create a File instance with MinIO mocking enabled.

    This is a convenience function that combines FileFactory creation with
    MinIO mocking. It creates a File instance using FileFactory while ensuring
    that any MinIO operations performed on that file will use mocked data.

    The function wraps FileFactory creation inside a MockMinIOContext, so
    the returned File instance will have its MinIO operations mocked for the
    duration of the context.

    Args:
        file_content: Optional custom content for MinIO operations.
                     If provided, this content will be returned when the file
                     is "downloaded" from MinIO. If None, uses default dummy content.
        **file_kwargs: Additional keyword arguments to pass to FileFactory.
                      These can include any valid FileFactory parameters such as
                      owner, dataset, capture, name, directory, etc.

    Returns:
        File: A File instance created by FileFactory with MinIO mocking enabled.
              The file will have all the standard FileFactory attributes plus
              mocked MinIO operations.

    Example:
        # Create a file with default MinIO content
        file = create_file_with_minio_mock(owner=user)

        # Create a file with custom MinIO content
        file = create_file_with_minio_mock(
            file_content=b"custom content",
            owner=user,
            dataset=dataset,
            name="test.h5"
        )

        # Create a file associated with a capture
        file = create_file_with_minio_mock(
            file_content=b"capture data",
            owner=user,
            capture=capture
        )

    Note:
        This function is equivalent to:
        ```python
        with MockMinIOContext(file_content):
            return FileFactory(**file_kwargs)
        ```
        but provides a more convenient interface for common use cases.
    """
    with MockMinIOContext(file_content):
        return FileFactory(**file_kwargs)


class RegistryApplicationFactory(DjangoModelFactory):
    """A federation registry application; its challenge token is ``"t"``."""

    class Meta:
        model = RegistryApplication

    fqdn = "site.example.edu"
    display_name = "Site"
    contact = SubFactory(UserFactory)
    challenge_token_hash = LazyFunction(lambda: hash_registry_challenge_token("t"))
