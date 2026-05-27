from __future__ import annotations

from copy import deepcopy
from string import Template
from typing import Any
import httpx

from posting.collection import RequestModel
from posting.urls import ensure_protocol, substitute_path_params
from posting.variables import SubstitutionError, VariableSnapshot


class RequestBuilder:
    """Service for building requests with variable substitution.
    
    This layer handles the transformation from a RequestModel (with variable
    templates) to a fully resolved request ready to be sent. The model remains
    pure data; all variable substitution logic lives here.
    
    Responsibilities:
    - Deep clone the request model to avoid mutating the original
    - Apply variable substitutions from a VariableSnapshot
    - Resolve path parameters into the URL
    - Ensure proper URL protocol
    - Build the final httpx.Request
    """
    
    @classmethod
    def build_resolved_request(
        cls,
        request_model: RequestModel,
        variables: VariableSnapshot | dict[str, Any],
        client: httpx.AsyncClient,
        trace_callback: Any = None,
    ) -> httpx.Request:
        """Build a fully resolved httpx request.
        
        Args:
            request_model: The original request model (will NOT be mutated)
            variables: Variables to use for template substitution
            client: The httpx client for building the request
            trace_callback: Optional callback for request tracing
            
        Returns:
            A fully resolved httpx.Request ready to be sent
            
        Raises:
            SubstitutionError: If any required variables are missing
        """
        variables_dict = (
            variables.as_dict() 
            if isinstance(variables, VariableSnapshot) 
            else variables
        )
        
        cloned_model = cls._clone_model(request_model)
        cls._apply_template(cloned_model, variables_dict)
        request = cls._build_httpx_request(cloned_model, client)
        
        if trace_callback is not None:
            request.extensions = {"trace": trace_callback}
        
        return request
    
    @classmethod
    def apply_template_to_model(
        cls,
        request_model: RequestModel,
        variables: VariableSnapshot | dict[str, Any],
    ) -> RequestModel:
        """Apply variable substitutions to a cloned copy of the model.
        
        This is useful for operations like curl export where we need the
        resolved model but not necessarily an httpx.Request.
        
        Args:
            request_model: The original request model (will NOT be mutated)
            variables: Variables to use for template substitution
            
        Returns:
            A new RequestModel with all variables resolved
            
        Raises:
            SubstitutionError: If any required variables are missing
        """
        variables_dict = (
            variables.as_dict() 
            if isinstance(variables, VariableSnapshot) 
            else variables
        )
        
        cloned_model = cls._clone_model(request_model)
        cls._apply_template(cloned_model, variables_dict)
        return cloned_model
    
    @staticmethod
    def _clone_model(request_model: RequestModel) -> RequestModel:
        """Deep clone the request model to avoid mutating the original."""
        return deepcopy(request_model)
    
    @staticmethod
    def _apply_template(
        request_model: RequestModel, 
        variables: dict[str, Any]
    ) -> None:
        """Apply variable substitutions to the request model.
        
        This mutates the provided model in place. Callers should pass
        a cloned model if the original needs to be preserved.
        
        Args:
            request_model: The request model to mutate
            variables: Variables to use for substitution
            
        Raises:
            SubstitutionError: If any required variables are missing
        """
        try:
            if request_model.path_params:
                for param in request_model.path_params:
                    template = Template(param.value)
                    param.value = template.substitute(variables)

            template = Template(request_model.url)
            request_model.url = template.substitute(variables)

            template = Template(request_model.description)
            request_model.description = template.substitute(variables)
            
            template = Template(request_model.options.proxy_url)
            request_model.options.proxy_url = template.substitute(variables)

            if request_model.body:
                if request_model.body.content:
                    template = Template(request_model.body.content)
                    request_model.body.content = template.substitute(variables)
                if request_model.body.form_data:
                    for item in request_model.body.form_data:
                        template = Template(item.name)
                        item.name = template.substitute(variables)
                        template = Template(item.value)
                        item.value = template.substitute(variables)

            for header in request_model.headers:
                template = Template(header.name)
                header.name = template.substitute(variables)
                template = Template(header.value)
                header.value = template.substitute(variables)
                
            for param in request_model.params:
                template = Template(param.name)
                param.name = template.substitute(variables)
                template = Template(param.value)
                param.value = template.substitute(variables)

            if request_model.auth is not None:
                if request_model.auth.basic is not None:
                    template = Template(request_model.auth.basic.username)
                    request_model.auth.basic.username = template.substitute(variables)
                    template = Template(request_model.auth.basic.password)
                    request_model.auth.basic.password = template.substitute(variables)
                if request_model.auth.digest is not None:
                    template = Template(request_model.auth.digest.username)
                    request_model.auth.digest.username = template.substitute(variables)
                    template = Template(request_model.auth.digest.password)
                    request_model.auth.digest.password = template.substitute(variables)
                if request_model.auth.bearer_token is not None:
                    template = Template(request_model.auth.bearer_token.token)
                    request_model.auth.bearer_token.token = template.substitute(variables)
            
            if request_model.path_params:
                substitutions = {p.name: p.value for p in request_model.path_params}
                request_model.url = substitute_path_params(
                    request_model.url, substitutions
                )

            request_model.url = ensure_protocol(request_model.url)

        except (KeyError, ValueError) as e:
            raise SubstitutionError(f"Variable not defined: {e}")
    
    @staticmethod
    def _build_httpx_request(
        request_model: RequestModel,
        client: httpx.AsyncClient,
    ) -> httpx.Request:
        """Build the final httpx.Request from the resolved model."""
        headers = httpx.Headers(
            [(header.name, header.value) for header in request_model.headers if header.enabled]
        )
        return client.build_request(
            method=request_model.method,
            url=request_model.url,
            **(request_model.body.to_httpx_args() if request_model.body else {}),
            headers=headers,
            params=httpx.QueryParams(
                [(param.name, param.value) for param in request_model.params if param.enabled]
            ),
            cookies=httpx.Cookies(
                [
                    (cookie.name, cookie.value)
                    for cookie in request_model.cookies
                    if cookie.enabled
                ]
            ),
        )
