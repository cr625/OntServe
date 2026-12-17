"""The images that the entity page shows for foaf:depiction
(web/ontology_routes/helpers/display.depiction_images)."""

from web.ontology_routes.helpers import depiction_images

BASE = 'https://ontserve.ontorealm.net/'


def test_an_image_among_the_static_files_gets_its_file_name():
    iri = BASE + 'static/depictions/physical-cases/episode-001.png'
    assert depiction_images({'depiction': iri}, BASE) == [
        {'iri': iri, 'static': 'depictions/physical-cases/episode-001.png'}]
    assert depiction_images({'depiction': [iri, iri]}, BASE.rstrip('/'))[1]['static']


def test_an_image_of_another_host_or_path_is_a_link_alone():
    other = 'https://example.org/static/arm.png'
    ontology = BASE + 'ontology/physical-cases'
    escape = BASE + 'static/../config/collections.yaml'
    images = depiction_images({'depiction': [other, ontology, escape]}, BASE)
    assert [image['static'] for image in images] == [None, None, None]
    assert [image['iri'] for image in images] == [other, ontology, escape]


def test_no_depiction_and_values_that_are_no_address():
    assert depiction_images({}, BASE) == []
    assert depiction_images(None, BASE) == []
    assert depiction_images({'depiction': ['a picture', 7, 'javascript:alert(1)']}, BASE) == []
