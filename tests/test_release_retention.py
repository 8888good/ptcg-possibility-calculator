from pathlib import Path
import sys
import pytest
sys.path.insert(0,str(Path(__file__).parents[1]))
from release_retention import retain,display_version,inventory,checked_child


@pytest.mark.parametrize('version,keep',[('0.5',True),('0.10',True),('1.0',True),('1.5',True),('2.0',True),('1.2',True),('1.1',False),('0.11',False),('0.9',False),('1.2.0',True),('1.1.0',False)])
def test_requested_retention_rule(version,keep):
    assert retain(version,'1.2') is keep


def test_aliases_and_new_latest_do_not_keep_a_previous_non_checkpoint():
    assert display_version('0.10.0')=='1.0'
    assert not retain('1.2','1.3') and retain('1.3','1.3')


def test_root_scope_unknown_files_and_running_app_are_protected(tmp_path):
    for name in ['PTCG-Windows-0.5','PTCG-Windows-0.10','PTCG-Windows-1.1','PTCG-Windows-1.2','PTCG-Strategy-Assistant','user-data']:
        (tmp_path/name).mkdir()
    plan=inventory(tmp_path,'1.2',running=[tmp_path/'PTCG-Windows-1.1/PTCG-Assistant.exe'])
    assert not plan['remove']
    assert plan['skipped'][0]['name']=='PTCG-Windows-1.1'
    with pytest.raises(ValueError): checked_child(tmp_path,tmp_path)
    with pytest.raises(ValueError): checked_child(tmp_path,tmp_path.parent/'other')


def test_sqlite_game_records_are_archived_with_integrity_before_cleanup(tmp_path):
    import sqlite3,zipfile,json
    from release_retention import backup_games
    folder=tmp_path/'PTCG-Windows-1.1'
    data=folder/'PTCG-Assistant/data'
    data.mkdir(parents=True)
    db=data/'cards.db'
    with sqlite3.connect(db) as conn:
        conn.execute('create table games (note text)')
        conn.execute('insert into games values (?)',('保留的牌局紀錄',))
    archive,count=backup_games(tmp_path,[{'name':folder.name}],'2026-11-28')
    assert count==1 and db.exists()
    with zipfile.ZipFile(archive) as z:
        mapping=json.loads(z.read('來源對照.json'))
        restored=tmp_path/'restored.db'
        restored.write_bytes(z.read(mapping[0]['archive_path']))
    with sqlite3.connect(restored) as conn:
        assert conn.execute('select note from games').fetchone()[0]=='保留的牌局紀錄'


def test_latest_source_and_user_data_archive_cannot_be_selected_as_obsolete(tmp_path):
    for name in ('PTCG-Strategy-Assistant','牌局資料保留-2026-11-28.zip'):
        (tmp_path/name).mkdir()
    plan=inventory(tmp_path,'1.2',extra_names=['PTCG-Strategy-Assistant','牌局資料保留-2026-11-28.zip'])
    assert not plan['remove']


def test_decimal_dpi_screenshots_obey_checkpoint_retention(tmp_path):
    for version in ('3.5','3.6','3.7'):
        for dpi in ('1.25','1.5'):
            (tmp_path/f'PTCG-path-1024x768-{dpi}-{version}.png').touch()
    plan=inventory(tmp_path,'3.7')
    assert {p['name'] for p in plan['remove']}=={
        'PTCG-path-1024x768-1.25-3.6.png','PTCG-path-1024x768-1.5-3.6.png'}
    assert len(plan['keep'])==4
