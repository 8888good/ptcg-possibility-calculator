"""Launch the desktop app, or run a reproducible JSON calculation via CLI."""
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description='PTCG H/I/J 抽牌機率分析')
    parser.add_argument('--state', help='牌局 JSON')
    parser.add_argument('--path-session',help='載入假設路徑JSON並重算目前節點；與GUI共用相同引擎')
    parser.add_argument('--path-output',type=Path,help='事件分析同時匯出共用互動路徑，不另跑一次模擬')
    parser.add_argument('--node-state-limit',type=int,default=256,help='每個互動節點獨立保留的卡況上限')
    parser.add_argument('--search-node-limit',type=int,default=96,help='每種喵喵限制的搜尋節點預算')
    parser.add_argument('--search-depth',type=int,default=6,help='策略搜尋深度')
    parser.add_argument('--search-seconds',type=int,default=4,help='每種限制搜尋秒數預算；後續統計整理另計')
    parser.add_argument('--import-deck', help='從台灣官方網站匯入牌組代碼或網址')
    parser.add_argument('--output', type=Path, help='命令列匯入的 JSON 輸出路徑')
    parser.add_argument('--target', action='append', default=[], help='版本 ID；重複指定代表 AND')
    parser.add_argument('--draws', type=int, default=0)
    parser.add_argument('--next-extra', type=int, default=0)
    parser.add_argument('--with-effects', action='store_true', help='使用含已支援卡牌效果的模擬分析')
    parser.add_argument('--typed',action='store_true',help='依卡牌種類、取得事件、指定目標與期限分析')
    parser.add_argument('--goal',default='acquire',help='typed目標，例如acquire／successfully_played／legally_usable')
    parser.add_argument('--horizon',default='current_turn',help='current_turn／next_turn_start／next_turn_end／cumulative')
    parser.add_argument('--statistics-mode',choices=['first','ever'],default='first')
    parser.add_argument('--opponent-scenario',choices=['none','supporter_locked_next'],default='none')
    parser.add_argument('--prize-draws',type=int,default=0,help='條件式：行動前假設可取獎張數；不預測擊倒')
    parser.add_argument('--samples', type=int, default=1000, help='含效果模式的模擬次數')
    parser.add_argument('--turn',type=int,help='手動牌局目前自己的第幾回合')
    parser.add_argument('--first-player',action='store_true',default=None,help='手動牌局為先攻')
    data_root = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else ROOT
    parser.add_argument('--data-dir', type=Path, default=data_root / 'data')
    parser.add_argument('--self-check', action='store_true', help='啟動介面後自動關閉，供封裝驗證')
    parser.add_argument('--screenshot', type=Path, help='供 self-check 儲存介面截圖')
    parser.add_argument('--native-duel',action='store_true',help='開啟獨立的 H／I／J 雙方對戰測試視窗')
    args = parser.parse_args()
    if args.path_session:
        from src.interactive_path import PathSession
        try:
            session=PathSession.from_dict(json.loads(Path(args.path_session).read_text(encoding='utf-8-sig')))
            session.evaluate(args.samples)
            body=json.dumps(session.to_dict(),ensure_ascii=False,indent=2)
            if args.output:args.output.write_text(body,encoding='utf-8')
            elif sys.stdout:print(body)
            return 0
        except (ValueError,OSError,TypeError,KeyError,TimeoutError) as exc:
            if args.output:args.output.write_text(json.dumps({'error':str(exc)},ensure_ascii=False),encoding='utf-8')
            return 2
    if args.import_deck:
        from src.website import import_website
        try:
            state = import_website(args.import_deck, args.data_dir / 'official-card-cache')
            body = json.dumps(state.to_dict(), ensure_ascii=False, indent=2)
            if args.output:
                args.output.write_text(body, encoding='utf-8')
            elif sys.stdout:
                print(body)
            return 0
        except Exception as exc:
            import traceback
            body = json.dumps({'error': str(exc), 'traceback': traceback.format_exc()}, ensure_ascii=False, indent=2)
            if args.output:
                args.output.write_text(body, encoding='utf-8')
            elif sys.stderr:
                print(body, file=sys.stderr)
            return 2
    if args.state:
        from src.importers import import_text
        from src.probability import Target, analyze
        try:
            state = import_text(Path(args.state).read_text(encoding='utf-8-sig'))
            targets = [Target(frozenset({cid}),goal=args.goal,horizon=args.horizon) for cid in args.target]
            if args.with_effects or args.typed:
                from src.acquisition_probability import analyze_acquisition
                if args.draws or args.next_extra:
                    raise ValueError('留手分析不加入額外抽牌或下回合抽牌，請移除 draws／next-extra。')
                context={}
                if args.turn is not None:
                    if args.turn<1:raise ValueError('自己的回合數須至少為1。')
                    context['turn']=args.turn
                if args.first_player is not None:context['first_player']=args.first_player
                if args.typed:
                    from src.shared_analysis import analyze as analyze_shared
                    artifact=analyze_shared(state,targets,particle_limit=args.node_state_limit,samples=args.samples,context=context,statistics_mode=args.statistics_mode,
                        opponent_scenario=args.opponent_scenario,prize_draws=args.prize_draws,search_node_limit=args.search_node_limit,search_depth=args.search_depth,search_time_limit=args.search_seconds)
                    result=artifact.probability_report
                    if args.path_output:args.path_output.write_text(json.dumps(artifact.path_session.to_dict(),ensure_ascii=False),encoding='utf-8')
                else:result = analyze_acquisition(state, targets, samples=args.samples,context=context)
            else:
                result = analyze(state, targets, args.draws, args.next_extra)
            body = json.dumps(result, ensure_ascii=False, indent=2)
            if args.output:
                args.output.write_text(body, encoding='utf-8')
            elif sys.stdout:
                print(body)
            return 0
        except (ValueError, OSError, TypeError, KeyError) as exc:
            if args.output:
                args.output.write_text(json.dumps({'error':str(exc)}, ensure_ascii=False), encoding='utf-8')
            elif sys.stderr:
                print(str(exc), file=sys.stderr)
            return 2
    try:
        from PySide6.QtWidgets import QApplication
        from src.ui import MainWindow, STYLE
    except ImportError as exc:
        print(f'介面相依套件載入失敗：{exc}\n原始碼版請執行 python -m pip install -r requirements.txt', file=sys.stderr)
        return 1
    app = QApplication(sys.argv[:1])
    app.setStyle('Fusion')
    app.setStyleSheet(STYLE)
    if args.native_duel:
        from src.native_duel_ui import NativeDuelDialog
        try:window=NativeDuelDialog()
        except (ValueError,RuntimeError,OSError) as exc:
            if args.output:args.output.write_text(json.dumps({'error':str(exc)},ensure_ascii=False),encoding='utf-8')
            if not args.self_check:
                from PySide6.QtWidgets import QMessageBox
                QMessageBox.warning(None,'完整對戰無法開啟',str(exc))
            return 1
    else:window = MainWindow(args.data_dir / 'cards.db')
    window.show()
    if args.self_check:
        from PySide6.QtCore import QTimer
        def finish_check():
            if args.screenshot:
                window.grab().save(str(args.screenshot))
            window.close()
        QTimer.singleShot(800, finish_check)
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
