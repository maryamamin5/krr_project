import streamlit as st
import pandas as pd
from SPARQLWrapper import SPARQLWrapper, JSON, POST, GET

# ================== CONFIG DEFAULTS ==================

# Your Fuseki dataset name (adjust if needed)
DEFAULT_DATASET = "ei_dataset"

DEFAULT_ENDPOINT_URL = f"http://localhost:3030/{DEFAULT_DATASET}/query"
DEFAULT_UPDATE_URL   = f"http://localhost:3030/{DEFAULT_DATASET}/update"

EX   = "http://www.semanticweb.org/user/ontologies/2025/10/untitled-ontology-6#"
RDFS = "http://www.w3.org/2000/01/rdf-schema#"

PREFIXES = f"""
PREFIX ex:   <{EX}>
PREFIX rdfs: <{RDFS}>
"""

# ================== LOW-LEVEL HELPERS ==================


def make_select_wrapper(endpoint_url: str) -> SPARQLWrapper:
    sw = SPARQLWrapper(endpoint_url)
    sw.setMethod(GET)
    sw.setReturnFormat(JSON)
    return sw


def make_update_wrapper(update_url: str) -> SPARQLWrapper:
    sw = SPARQLWrapper(update_url)
    sw.setMethod(POST)
    return sw


def run_select(endpoint_url: str, query: str):
    """Run a SELECT query and return (headers, rows_as_dicts) or ([], [])."""
    sparql = make_select_wrapper(endpoint_url)
    sparql.setQuery(PREFIXES + query)
    try:
        results = sparql.query().convert()
    except Exception as e:
        st.error(f"Error running query: {e}")
        st.info(f"Is Fuseki running at {endpoint_url}?")
        return [], []

    if isinstance(results, (bytes, str)):
        st.error("Non-JSON response from Fuseki (likely HTML error page).")
        st.code(
            results[:300] if isinstance(results, bytes) else results[:300],
            language="html",
        )
        return [], []

    head = results.get("head", {}).get("vars", [])
    bindings = results.get("results", {}).get("bindings", [])

    rows = []
    for b in bindings:
        row = {}
        for h in head:
            row[h] = b.get(h, {}).get("value", "")
        rows.append(row)

    return head, rows


def run_update(update_url: str, update_query: str):
    """Run an UPDATE query (INSERT/DELETE)."""
    sparql = make_update_wrapper(update_url)
    sparql.setQuery(PREFIXES + update_query)
    try:
        sparql.query()
        st.success("✅ UPDATE executed successfully.")
    except Exception as e:
        st.error(f"Error running UPDATE: {e}")


# ================== HIGH-LEVEL OPERATIONS ==================


def triple_count(endpoint_url: str):
    query = "SELECT (COUNT(*) AS ?triples) WHERE { ?s ?p ?o }"
    return run_select(endpoint_url, query)


def class_counts(endpoint_url: str):
    query = """
    SELECT (STRAFTER(STR(?class), "#") AS ?className) (COUNT(?x) AS ?count)
    WHERE {
      VALUES ?class { ex:Person ex:Organization ex:Location ex:Event ex:Document }
      ?x a ?class .
    }
    GROUP BY ?class
    ORDER BY DESC(?count)
    """
    return run_select(endpoint_url, query)


def list_worksfor(endpoint_url: str):
    query = """
    SELECT ?personLabel ?orgLabel
    WHERE {
      ?p a ex:Person ; ex:worksFor ?o .
      OPTIONAL { ?p rdfs:label ?personLabel }
      OPTIONAL { ?o rdfs:label ?orgLabel }
    }
    LIMIT 100
    """
    return run_select(endpoint_url, query)


def list_doc_authors(endpoint_url: str):
    query = """
    SELECT ?docLabel ?authorLabel
    WHERE {
      ?d a ex:Document ; ex:hasAuthor ?a .
      OPTIONAL { ?d rdfs:label ?docLabel }
      OPTIONAL { ?a rdfs:label ?authorLabel }
    }
    ORDER BY ?docLabel
    LIMIT 100
    """
    return run_select(endpoint_url, query)


def list_event_locations(endpoint_url: str):
    query = """
    SELECT ?eventLabel ?locLabel
    WHERE {
      ?e a ex:Event ; ex:locatedIn ?loc .
      OPTIONAL { ?e rdfs:label ?eventLabel }
      OPTIONAL { ?loc rdfs:label ?locLabel }
    }
    LIMIT 100
    """
    return run_select(endpoint_url, query)


def list_participations(endpoint_url: str):
    query = """
    SELECT ?personLabel ?eventLabel
    WHERE {
      ?p a ex:Person ; ex:participatesIn ?ev .
      OPTIONAL { ?p rdfs:label ?personLabel }
      OPTIONAL { ?ev rdfs:label ?eventLabel }
    }
    LIMIT 100
    """
    return run_select(endpoint_url, query)


def list_references(endpoint_url: str):
    query = """
    SELECT ?srcLabel ?dstLabel
    WHERE {
      ?src a ex:Document ; ex:references ?dst .
      OPTIONAL { ?src rdfs:label ?srcLabel }
      OPTIONAL { ?dst rdfs:label ?dstLabel }
    }
    LIMIT 100
    """
    return run_select(endpoint_url, query)


def add_entity(update_url: str, entity_type: str, entity_name: str):
    """
    entity_type: Person, Organization, Location, Event, Document
    entity_name: Daniel_Goleman (no spaces)
    """
    if not entity_name:
        st.warning("Please provide an entity name.")
        return

    insert_query = f"""
    INSERT DATA {{
      ex:{entity_name} a ex:{entity_type} ;
                       rdfs:label "{entity_name.replace('_', ' ')}" .
    }}
    """
    run_update(update_url, insert_query)


def delete_entity(update_url: str, entity_name: str):
    """
    Deletes all triples where ex:entity_name is subject or object.
    """
    if not entity_name:
        st.warning("Please provide an entity name.")
        return

    delete_query = f"""
    DELETE WHERE {{
      ex:{entity_name} ?p ?o .
    }};
    DELETE WHERE {{
      ?s ?p2 ex:{entity_name} .
    }};
    """
    run_update(update_url, delete_query)


def find_relationships(endpoint_url: str, local_name: str):
    query_out = f"""
    SELECT (STRAFTER(STR(?p), "#") AS ?prop) ?o
    WHERE {{
      ex:{local_name} ?p ?o .
    }}
    """

    query_in = f"""
    SELECT (STRAFTER(STR(?p), "#") AS ?prop) ?s
    WHERE {{
      ?s ?p ex:{local_name} .
    }}
    """

    st.subheader("Outgoing relationships (ex:{})".format(local_name))
    h_out, rows_out = run_select(endpoint_url, query_out)
    if rows_out:
        st.dataframe(pd.DataFrame(rows_out))
    else:
        st.info("No outgoing relationships found.")

    st.subheader("Incoming relationships (→ ex:{})".format(local_name))
    h_in, rows_in = run_select(endpoint_url, query_in)
    if rows_in:
        st.dataframe(pd.DataFrame(rows_in))
    else:
        st.info("No incoming relationships found.")


def search_entities(endpoint_url: str, term: str):
    query = f"""
    SELECT (STRAFTER(STR(?x), "#") AS ?localName) ?label
    WHERE {{
      ?x rdfs:label ?label .
      FILTER(CONTAINS(LCASE(?label), LCASE("{term}")))
    }}
    LIMIT 100
    """
    return run_select(endpoint_url, query)


# ================== STREAMLIT APP ==================


def main():
    st.set_page_config(
        page_title="EI Ontology Explorer",
        page_icon="🧠😑",
        layout="wide",
    )

    # Cute header
    st.markdown(
        """
        <style>
        .big-title {
            font-size: 32px;
            font-weight: 800;
            color: #e91e63;
            text-align: center;
        }
        .subtitle {
            text-align: center;
            color: #ff80ab;
        }
        </style>
        <div class="big-title"> Emotional Intelligence Ontology Explorer </div>
        <div class="subtitle">Browse · Query · Add cute entities · Inspect relationships</div>
        <br/>
        """,
        unsafe_allow_html=True,
    )

    # Sidebar: connection + actions
    st.sidebar.header("⚙️ Connection settings")
    endpoint = st.sidebar.text_input("SPARQL endpoint (query)", DEFAULT_ENDPOINT_URL)
    update = st.sidebar.text_input("SPARQL update endpoint", DEFAULT_UPDATE_URL)

    st.sidebar.caption(
        "Make sure Fuseki is running and dataset 'ei_dataset' exists and contains your ontology."
    )

    tab_overview, tab_queries, tab_manage, tab_inspect = st.tabs(
        ["🌸 Overview", "📊 Browse & Queries", "🧸 Manage Entities", "🔍 Inspect Individual"]
    )

    # ---------- Overview tab ----------
    with tab_overview:
        st.subheader("Dataset overview ✨")

        col1, col2 = st.columns(2)

        with col1:
            st.markdown("**Triple count**")
            if st.button("Count triples 💅"):
                h, rows = triple_count(endpoint)
                if rows:
                    st.metric("Total triples", rows[0].get("triples", "0"))

        with col2:
            st.markdown("**Instances per core class**")
            if st.button("Show class counts "):
                h, rows = class_counts(endpoint)
                if rows:
                    df = pd.DataFrame(rows)
                    st.dataframe(df)

    # ---------- Queries tab ----------
    with tab_queries:
        st.subheader("Predefined queries 📊")

        query_choice = st.selectbox(
            "Choose a query to run:",
            [
                "Triple count",
                "Class counts",
                "Person worksFor Organization",
                "Document hasAuthor Person",
                "Event locatedIn Location",
                "Person participatesIn Event",
                "Document references Document",
            ],
        )

        if st.button("Run selected query "):
            if query_choice == "Triple count":
                h, rows = triple_count(endpoint)
            elif query_choice == "Class counts":
                h, rows = class_counts(endpoint)
            elif query_choice == "Person worksFor Organization":
                h, rows = list_worksfor(endpoint)
            elif query_choice == "Document hasAuthor Person":
                h, rows = list_doc_authors(endpoint)
            elif query_choice == "Event locatedIn Location":
                h, rows = list_event_locations(endpoint)
            elif query_choice == "Person participatesIn Event":
                h, rows = list_participations(endpoint)
            else:
                h, rows = list_references(endpoint)

            if rows:
                df = pd.DataFrame(rows)
                st.dataframe(df)
            else:
                st.info("No results found for this query.")

    # ---------- Manage Entities tab ----------
    with tab_manage:
        st.subheader("Add / Remove / Search entities 🧸")

        col_add, col_delete = st.columns(2)

        with col_add:
            st.markdown("**Add new entity**")
            etype = st.selectbox(
                "Entity type",
                ["Person", "Organization", "Location", "Event", "Document"],
                key="etype_add",
            )
            ename = st.text_input("Local name (use underscores instead of spaces)", key="ename_add")
            if st.button("Add entity ✨"):
                add_entity(update, etype, ename)

        with col_delete:
            st.markdown("**Delete entity**")
            del_name = st.text_input("Local name to delete", key="ename_delete")
            st.caption("This will remove all triples where this entity is subject or object.")
            if st.button("Delete entity 💀"):
                delete_entity(update, del_name)

        st.markdown("---")
        st.markdown("**Search entities by label 🔍**")
        term = st.text_input("Search term (part of label)", key="search_term")
        if st.button("Search 💅"):
            if term.strip():
                h, rows = search_entities(endpoint, term.strip())
                if rows:
                    df = pd.DataFrame(rows)
                    st.dataframe(df)
                else:
                    st.info("No matching entities found.")
            else:
                st.warning("Please enter a search term.")

    # ---------- Inspect Individual tab ----------
    with tab_inspect:
        st.subheader("Inspect individual relationships 🔎")
        lname = st.text_input(
            "Local name (e.g. Daniel_Goleman if IRI ends with #Daniel_Goleman)",
            key="inspect_local_name",
        )
        if st.button("Show relationships "):
            if lname.strip():
                find_relationships(endpoint, lname.strip())
            else:
                st.warning("Please provide a local name.")




if __name__ == "__main__":
    main()

#cd "C:\Users\User\Desktop\KRR miniproject2"
# streamlit run ei_streamlit_gui.py