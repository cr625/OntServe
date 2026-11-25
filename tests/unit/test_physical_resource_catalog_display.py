from web.collection_catalog import catalog_view


def test_catalog_uses_type_subclass_links_positions_and_featured_terms():
    ttl = """
        @prefix p: <https://ontserve.ontorealm.net/ontology/physical-systems#> .
        @prefix x: <urn:test:> .
        @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
        @prefix schema: <https://schema.org/> .
        x:doc p:describesCatalog x:catalog .
        x:catalog a p:OntologyCatalog ; p:hasCatalogEntry x:reuse, x:dual .
        p:CaseLibraryEntry rdfs:subClassOf x:bases .
        x:bases rdfs:subClassOf p:OntologyCatalogEntry ; schema:position 1 .
        x:rules rdfs:subClassOf p:OntologyCatalogEntry ; schema:position 2 .
        x:profiles rdfs:subClassOf p:OntologyCatalogEntry ; schema:position 3 .
        x:reuse a p:CaseLibraryEntry, x:bases ; p:catalogedOntology x:arbitraryLibrary .
        x:dual a x:rules, x:profiles ; p:catalogedOntology x:arbitraryGuard ;
            p:featuredTerm x:arbitraryRule .
        x:other a x:rules ; p:catalogedOntology x:outOfScope .
    """

    def link(uri, label):
        return {"label": label or uri, "href": uri}

    view = catalog_view(ttl, "urn:test:doc", link)
    assert view["count"] == 2
    assert view["library_iris"] == ["urn:test:arbitraryLibrary"]
    bases, rules, profiles = view["hierarchy"]["children"]
    assert bases["kind"]["href"] == "urn:test:bases" and not bases["entries"]
    assert bases["children"][0]["entries"][0]["documents"][0]["href"] == "urn:test:arbitraryLibrary"
    assert rules["entries"] == profiles["entries"]
    assert len(rules["entries"]) == 1 and rules["entries"][0]["terms"][0]["href"] == "urn:test:arbitraryRule"
    assert catalog_view(ttl, "urn:test:other", link) is None
