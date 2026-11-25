from web.case_base_display import case_base_view


def test_set_members_grouped_by_assertions_and_shared_runs_count_once():
    ttl = """
        @prefix d: <urn:demo:> .
        @prefix p: <https://ontserve.ontorealm.net/ontology/physical-systems#> .
        @prefix owl: <http://www.w3.org/2002/07/owl#> .
        @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
        d: a owl:Ontology ; p:organizesCaseSet d:set ; rdfs:comment "Scope" .
        d:set p:hasCase d:a, d:b ; p:hasContextObservation d:review .
        d:a a p:SimulationCase ; p:adaptsCase d:b ; p:caseCategory d:one, d:two ;
            p:hasSetup d:setup ; p:hasRecord d:run .
        d:b a p:SimulationCase ; p:caseCategory d:one ; p:hasRecord d:run .
        d:run a p:SimulationRunRecord .
        d:outside p:caseCategory d:two ; p:hasRecord d:unrelatedRun .
        d:setup p:equipmentModelType d:ArmModel .
        d:review p:documentsExecution d:sourceEpisode .
    """
    def link(iri, label):
        return {"label": label or iri, "href": iri}

    view = case_base_view(ttl, "urn:demo:", link)
    group, = view["sets"]
    assert group["case_count"] == 2 and group["adapted_count"] == 1
    assert group["simulation_count"] == 2 and group["run_count"] == 1
    assert [g["category"]["href"] for g in group["groups"]] == ["urn:demo:one", "urn:demo:two"]
    assert [len(g["entries"]) for g in group["groups"]] == [2, 1]
    assert group["groups"][1]["entries"][0]["sources"] == [link("urn:demo:b", None)]
    assert group["simulation_run_count"] == 1
    assert group["setups"] == [link("urn:demo:setup", None)]
    assert group["models"] == [link("urn:demo:ArmModel", None)]
    assert group["context"][0]["episodes"] == [link("urn:demo:sourceEpisode", None)]
    assert str(view["description"]) == "Scope"
    assert case_base_view(ttl, "urn:another", link) is None
    assert case_base_view("", "urn:demo:", link) is None


def test_imported_sets_yield_unique_cases_and_shared_runs_only_once_in_tree():
    library = """
        @prefix l: <urn:library:> .
        @prefix x: <urn:shelf:> .
        @prefix p: <https://ontserve.ontorealm.net/ontology/physical-systems#> .
        @prefix owl: <http://www.w3.org/2002/07/owl#> .
        l: a owl:Ontology ; p:organizesCaseSet l:root ; owl:imports x: .
        l:root p:hasCaseSubset x:root .
    """
    shelf = """
        @prefix x: <urn:shelf:> .
        @prefix p: <https://ontserve.ontorealm.net/ontology/physical-systems#> .
        @prefix owl: <http://www.w3.org/2002/07/owl#> .
        x: a owl:Ontology ; p:organizesCaseSet x:root .
        x:root p:hasCase x:a, x:b ; p:hasCaseSubset x:grasp .
        x:grasp p:hasCaseSubset x:withdraw ; p:hasCase x:a, x:b .
        x:withdraw p:hasCase x:b .
        x:a p:hasRecord x:sharedRun .
        x:b p:hasRecord x:sharedRun ; p:adaptsCase x:a .
    """
    def link(iri,label):
        return {"href":iri,"label":label or iri}
    group, = case_base_view(library, "urn:library:", link, {"urn:shelf:":shelf}.get)["sets"]
    assert (group["case_count"], group["run_count"], group["adapted_count"]) == (2, 1, 1)
    root = group["tree"]
    shelf_root, = root["children"]
    grasp, = shelf_root["children"]
    withdraw, = grasp["children"]
    assert root["complete"] and not root["entries"] and not shelf_root["entries"]
    assert [leaf["case"]["href"] for leaf in grasp["entries"]] == ["urn:shelf:a"]
    assert [leaf["case"]["href"] for leaf in withdraw["entries"]] == ["urn:shelf:b"]
    assert withdraw["entries"][0]["sources"] == [link("urn:shelf:a",None)]
    assert not case_base_view(library, "urn:library:", link)["sets"][0]["tree"]["complete"]
