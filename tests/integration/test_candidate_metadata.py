"""The metadata row of a submitted candidate concept.

Needs ONTSERVE_DB_URL to name a scratch database with the OntServe schema
(for example a copy made with pg_dump --schema-only); the test writes one
candidate and removes it again.
"""

from uuid import uuid4


def test_submission_keeps_candidate_metadata(concept_manager, pg_storage):
    """The source text, the model confidence and the extraction metadata land
    in candidate_metadata; the extraction method and the reasoning of the
    model stay on the concept row."""
    uri = f'http://example.org/test/candidate-metadata#{uuid4().hex}'
    result = concept_manager.submit_candidate_concept({
        'label': 'Metadata Probe (Role)',
        'category': 'Role',
        'uri': uri,
        'source_text': 'Engineer A reviewed the drawings.',
        'llm_confidence': 0.8,
        'extraction_method': 'llm_extraction',
        'llm_reasoning': 'A named role in the facts.',
        'extraction_metadata': {'section': 'facts'},
    }, domain_id='engineering-ethics', submitted_by='candidate-metadata-test')
    assert result['success'], result
    concept_id = result['concept_db_id']
    try:
        row = pg_storage._execute_query(
            'SELECT source_text, llm_confidence, metadata FROM candidate_metadata WHERE concept_id = %s',
            (concept_id,), fetch_one=True)
        assert row is not None
        assert row['source_text'] == 'Engineer A reviewed the drawings.'
        assert row['llm_confidence'] == 0.8
        assert row['metadata'] == {'section': 'facts'}

        concept = pg_storage._execute_query(
            'SELECT extraction_method, llm_reasoning FROM concepts WHERE id = %s',
            (concept_id,), fetch_one=True)
        assert concept['extraction_method'] == 'llm_extraction'
        assert concept['llm_reasoning'] == 'A named role in the facts.'
    finally:
        for table, column in (('approval_workflows', 'concept_id'),
                              ('candidate_metadata', 'concept_id'),
                              ('concepts', 'id')):
            pg_storage._execute_query(f'DELETE FROM {table} WHERE {column} = %s', (concept_id,))
