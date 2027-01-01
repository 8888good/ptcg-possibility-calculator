from fractions import Fraction
import pytest
from test_interactive_path import start,draw_action


def test_selected_card_counts_one_or_more_copies_and_ignores_other_cards():
    session=start();session.act(draw_action(session))
    before=session.fingerprint();path_probability=session.current.cumulative_probability
    # Draw3 from20 with2 target copies:324 of1140 equally likely draws
    # contain at least1 target; this includes the draws with2 targets.
    assert session.draw_card_probability('g')==Fraction(324,1140)
    assert session.draw_card_probability('g')>session.outcome_probability({'g':1})
    assert session.draw_card_probability('w')==0
    assert session.fingerprint()==before and session.current.cumulative_probability==path_probability


def test_selected_probability_conditions_on_previous_results_and_known_order():
    session=start();session.act(draw_action(session));session.draw({'g':0,'u':1})
    assert session.current.cumulative_probability<1
    session.act(draw_action(session))
    # The previous draw missed both targets, leaving2 target copies in17.
    assert session.draw_card_probability('g')==Fraction(225,680)
    known=start(known_top=['g','u','e']);known.act(draw_action(known))
    assert known.draw_card_probability('g')==1
    bottom=start(known_bottom=['g','g']);bottom.act(draw_action(bottom))
    assert bottom.draw_card_probability('g')==0
    with pytest.raises(ValueError,match='牌組'):bottom.draw_card_probability('missing')
    with pytest.raises(ValueError,match='目前沒有'):start().draw_card_probability('g')


def test_selected_row_probability_is_independent_of_result_quantity_fields(tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from src.ui import MainWindow
    app=QApplication.instance() or QApplication([]);w=MainWindow(tmp_path/'preview.db')
    page=w.desktop_layout.path_page;session=start();session.act(draw_action(session))
    page.session=session;page.refresh_choices()
    def row(cid):return next(r for r in range(page.counts.rowCount()) if page.counts.item(r,0).data(Qt.ItemDataRole.UserRole)==cid)
    page.counts.setCurrentCell(row('g'),0)
    assert page.spins['g'].value()==0 and '28.4%' in page.draw_probability.text()
    assert '至少抽到1張' in page.draw_probability.text() and '此抽牌結果發生率' not in page.total.text()
    original=page.draw_probability.text()
    page.spins['u'].setValue(1);page.counts.setCurrentCell(row('g'),0)
    assert page.draw_probability.text()==original
    page.counts.setCurrentCell(row('u'),0)
    assert '40.4%' in page.draw_probability.text() and '高級球' in page.draw_probability.text()
    page.spins['g'].setValue(1)
    assert page.counts.currentRow()==row('g') and page.draw_probability.text()==original
    # The result editor still submits its exact observations, independently
    # of the probability being inspected.
    page.transform_selection(session)(session)
    assert session.current.branch_probability==Fraction(90,1140)
    page.refresh_choices();assert page.draw_probability.isHidden()
    w.close();app.processEvents()
