from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.session import init_db
from app.models.project import Project


def test_init_db_creates_tables_and_keeps_existing_data(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    init_db(engine)
    with Session(engine) as session:
        session.add(Project(name="混凝土研究"))
        session.commit()

    init_db(engine)
    with Session(engine) as session:
        project = session.query(Project).one()
        assert project.name == "混凝土研究"
        assert project.domain == "engineering_materials"
