from fastapi import HTTPException, params
from utils.mistral import caller_credentials


def require_caller():
    credentials = caller_credentials()
    if credentials is None:
        raise HTTPException(status_code=401, detail="Sign in required")
    return credentials


dependencies: tuple[params.Depends, ...] = (params.Depends(require_caller),)
