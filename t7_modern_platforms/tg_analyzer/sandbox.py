from datetime import timedelta
from pathlib import Path

import sys
sys.path.append(str(Path(__file__).resolve().parent / 'src'))

import tg_analyzer.db.connection as conn
from tg_analyzer.config import CONF
from tg_analyzer.db.connection import DBManager
from tg_analyzer.services.tg_manager import TgManager
from tg_analyzer.services.sync_manager import SyncManager
from tg_analyzer.services.text_parser import TextParser

async def sandbox_main():
    # conn.DBUtils.wipe_db(CONF.db.sync_url)
    # return
    conn.DBUtils.create_db(CONF.db.sync_url)
    db_manager = DBManager(CONF.db.url)
    tg_manager = TgManager(
        text_parser=TextParser(),
        session_path=CONF.tg.session_path,
        api_id=CONF.tg.api_id,
        api_hash=CONF.tg.api_hash
    )
    sync_manager = SyncManager(
        db_manager=db_manager,
        tg_manager=tg_manager,
        updated_ttl=CONF.sync.updated_ttl,
        last_viewed_ttl=CONF.sync.last_viewed_ttl,
        hot_count=CONF.sync.hot_count,
        cold_count=CONF.sync.cold_count,
        max_channels=CONF.sync.max_channels,
    )

    async with db_manager.lifespan():
        print(f"Authered as {(await tg_manager.auth_qr()).first_name}")
        await conn.DBUtils.create_tables(db_manager.engine)
        test_username = "IT_Portal"
        
        print(f"1. Channel search: @{test_username}...")
        try:
            async with tg_manager.lifespan():
                print("Run SyncManager.sync_channel...")
                count = await sync_manager.sync_channel(test_username)
                print(f"rows_affected={count}")
                print("   [OK] Synced!")
                
        except Exception as e:
            print(f"   [ERROR] Something was wrong: {e}")

if __name__ == '__main__':
    import asyncio 
    asyncio.run(sandbox_main())