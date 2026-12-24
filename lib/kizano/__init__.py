
import os
import yaml
import kizano.logger as logger
import kizano.utils as utils
import kizano.tickets as tickets
getLogger = logger.getLogger

log = logger.getLogger(__name__)

def _load_failure(error: Exception) -> str:
    '''
    Describe why a config file didn't load without quoting the file. YAML and merge errors hold
    parts of the content in their message, and config files hold credentials.
    '''
    if isinstance(error, OSError):
        return f'{type(error).__name__}: {error.strerror}'
    mark: yaml.Mark | None = getattr(error, 'problem_mark', None)
    if mark is not None:
        return f'{type(error).__name__} at line {mark.line + 1}, column {mark.column + 1}'
    return type(error).__name__

class Config(object):
    '''
    Configuration object that tracks config in /etc/${APP_NAME}/config.yml and
    in ~/.config/${APP_NAME}/config.yml

    Returns a cached version of the config if we've asked the filesystem for it before for
    faster IO in subsequent reads.

    Reads system config in `/etc`, then overlays user config on top of that.
    Arrays are appended when encountered.
    '''

    # Make the app name configurable, but don't allow path injection.
    APP_NAME = os.path.basename(os.environ.get('KIZANO_PROJECT', 'kizano'))
    __CONFIGCACHE = {}

    @staticmethod
    def getConfigFiles() -> list[str]:
        '''
        The files getConfig() reads, in order: the system config, then the user config over it.
        '''
        return [
            os.path.join(os.path.sep, 'etc', Config.APP_NAME, 'config.yml'),
            # expanduser() falls back to the password database when $HOME isn't set.
            os.path.join(os.path.expanduser('~'), '.config', Config.APP_NAME, 'config.yml'),
        ]

    @staticmethod
    def getConfig():
        """
        Static method for getting configuration for this app, be it cron, client or server.
        """
        if Config.__CONFIGCACHE:
            log.debug('Cache-HIT: Returning config from cache')
            return Config.__CONFIGCACHE
        for cfgfile in Config.getConfigFiles():
            try:
                cfg = utils.read_yaml(cfgfile)
                log.info(f'Found and loaded {cfgfile}')
                Config.__CONFIGCACHE = utils.dictmerge(Config.__CONFIGCACHE, cfg)
            except FileNotFoundError:
                # Both files are optional, so a missing one isn't a problem.
                log.info(f'Did not load {cfgfile}, reason=file not found')
            except Exception as e:
                log.warning(f'Did not load {cfgfile}, reason={_load_failure(e)}')
        log.debug('Cache-Miss: Config loaded!')
        return Config.__CONFIGCACHE

    @staticmethod
    def clearCache():
        '''
        Static method to clear the cache and force a config reload in future.
        '''
        Config.__CONFIGCACHE = {}

    @staticmethod
    def setAppName(name: str):
        '''
        Changes the app name to be used throughout the configuration object.
        '''
        Config.APP_NAME = name

def getConfig(): return Config.getConfig()

__all__ = ['getLogger', 'getConfig', 'logger', 'Config', 'tickets', 'utils']
